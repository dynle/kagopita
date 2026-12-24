"""Session and account endpoints for Kagopita."""

import hashlib
import secrets
import time
from collections import OrderedDict
from ipaddress import ip_address
from threading import BoundedSemaphore, Lock
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StringConstraints, StrictBool

from database.accounts import Accounts, DuplicateLogin, InvalidCredentials, InvalidMasterPassword
from database.cloud import CloudAccounts, CloudStore
from web.approvals import MailUnavailable, send_approval, token_digest
from web.images import CLOUD_UPLOAD_BYTES

SESSION_COOKIE = "kagopita_session"
SESSION_SECONDS = 12 * 60 * 60
MAX_SESSIONS = 1024
IP_WINDOW = 60
MAX_RATE_BUCKETS = 1024

LoginID = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_.-]{3,32}$")]
BoundedPassword = Annotated[str, StringConstraints(min_length=1, max_length=128)]
NewPassword = Annotated[str, StringConstraints(min_length=8, max_length=128)]


class LoginInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    login_id: LoginID
    password: BoundedPassword


class SignupInput(LoginInput):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    password: NewPassword
    admin: StrictBool = False
    master_password: Annotated[str, StringConstraints(max_length=128)] = ""


class ApprovalInput(BaseModel):
    token: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]


class MasterInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: BoundedPassword
    new_password: NewPassword


class Auth:
    def __init__(self, accounts: Accounts | CloudAccounts, cloud: CloudStore | None = None, *, vercel=False):
        self.accounts = accounts
        self.cloud = cloud
        self.vercel = vercel
        self.lock = Lock()
        self.sessions: OrderedDict[str, tuple[str, float]] = OrderedDict()
        self.attempts: dict[tuple[str, str], tuple[int, float]] = {}
        self.password_slots = BoundedSemaphore(2)

    @staticmethod
    def _token_key(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def end_session(self, request: Request) -> None:
        token = request.cookies.get(SESSION_COOKIE)
        if token and self.cloud:
            self.cloud.end_session(self._token_key(token))
        elif token:
            with self.lock:
                self.sessions.pop(self._token_key(token), None)

    def start_session(self, request: Request, response: Response, user_id: str) -> None:
        self.end_session(request)
        token = secrets.token_urlsafe(32)
        if self.cloud:
            self.cloud.start_session(self._token_key(token), user_id, SESSION_SECONDS)
        else:
            now = time.monotonic()
            with self.lock:
                while self.sessions and (next(iter(self.sessions.values()))[1] <= now
                                         or len(self.sessions) >= MAX_SESSIONS):
                    self.sessions.popitem(last=False)
                self.sessions[self._token_key(token)] = (user_id, now + SESSION_SECONDS)
        response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_SECONDS,
                            httponly=True, secure=self.vercel or request.url.scheme == "https",
                            samesite="strict", path="/")

    def current_user(self, request: Request) -> dict | None:
        token = request.cookies.get(SESSION_COOKIE)
        if not token:
            return None
        if self.cloud:
            return self.cloud.session_user(self._token_key(token))
        with self.lock:
            key = self._token_key(token)
            session = self.sessions.get(key)
            if not session:
                return None
            user_id, expires_at = session
            if expires_at <= time.monotonic():
                self.sessions.pop(key, None)
                return None
        return self.accounts.find_user(user_id)

    def require_user(self, request: Request) -> dict:
        user = self.current_user(request)
        if user is None:
            raise HTTPException(401, "Sign in required.")
        return user

    def require_admin(self, request: Request) -> dict:
        user = self.require_user(request)
        if user["role"] != "admin":
            raise HTTPException(403, "Administrator access required.")
        return user

    def rate_limit(self, request: Request, action: str, maximum: int) -> None:
        host = request.client.host if request.client else "unknown"
        if self.cloud:
            # Vercel overwrites this header at its edge.
            if self.vercel:
                host = request.headers.get("x-vercel-forwarded-for", host)
            try:
                ip = str(ip_address(host))
            except ValueError:
                ip = "0.0.0.0"
            if not self.cloud.allow_attempt(action, ip, maximum, IP_WINDOW):
                raise HTTPException(429, "Too many account requests. Try again later.")
            return
        key = (action, host)
        now = time.monotonic()
        with self.lock:
            self.attempts = {k: entry for k, entry in self.attempts.items() if entry[1] > now}
            if key not in self.attempts and len(self.attempts) >= MAX_RATE_BUCKETS:
                raise HTTPException(429, "Too many account requests. Try again later.")
            count, expires = self.attempts.get(key, (0, now + IP_WINDOW))
            if count >= maximum:
                raise HTTPException(429, "Too many account requests. Try again later.")
            self.attempts[key] = (count + 1, expires)

    def password_operation(self, operation, *args, **kwargs):
        if not self.password_slots.acquire(blocking=False):
            raise HTTPException(429, "Too many account requests. Try again later.")
        try:
            return operation(*args, **kwargs)
        finally:
            self.password_slots.release()


def _require_secure_connection(request: Request) -> None:
    loopback = {"localhost", "127.0.0.1", "::1"}
    if request.url.scheme != "https" and (
        request.url.hostname not in loopback or not request.client or request.client.host not in loopback
    ):
        raise HTTPException(403, "Use HTTPS to sign in from another device.")


def setup_auth(app: FastAPI, accounts: Accounts | CloudAccounts, cloud: CloudStore | None = None,
               *, vercel=False) -> Auth:
    auth = Auth(accounts, cloud, vercel=vercel)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api/auth/"):
            # Validation errors can contain the submitted credentials.
            return JSONResponse({"detail": "Check the account form."}, status_code=422)
        return await request_validation_exception_handler(request, exc)

    @app.get("/api/auth/session")
    def session(request: Request):
        result = {"user": auth.current_user(request)}
        if cloud:
            result["admin_signup_enabled"] = False
        if vercel:
            result["photo_max_bytes"] = CLOUD_UPLOAD_BYTES
        return result

    @app.post("/api/auth/signup", status_code=201)
    def signup(values: SignupInput, request: Request, response: Response):
        _require_secure_connection(request)
        auth.rate_limit(request, "signup", 8)
        if values.admin:
            if cloud:
                raise HTTPException(403, "Administrator signup is disabled.")
            auth.rate_limit(request, "admin-signup", 5)
        if cloud:
            token = secrets.token_urlsafe(32)
            digest = token_digest(token)
            try:
                auth.password_operation(cloud.accounts.request_signup, values.name,
                                        values.login_id, values.password, digest)
            except DuplicateLogin as exc:
                raise HTTPException(409, "This login ID is registered or pending.") from exc
            try:
                send_approval(values.name, values.login_id, token)
            except MailUnavailable:
                cloud.accounts.cancel_signup(digest)
                raise HTTPException(503, "Could not send the approval request.") from None
            response.status_code = 202
            return {"pending": True}

        try:
            user = auth.password_operation(accounts.register, **values.model_dump())
        except DuplicateLogin as exc:
            raise HTTPException(409, "This login ID is already registered.") from exc
        except InvalidMasterPassword as exc:
            raise HTTPException(403, "Incorrect master password.") from exc
        auth.start_session(request, response, user["user_id"])
        return {"user": user}

    @app.post("/api/auth/approve")
    def approve(values: ApprovalInput, request: Request):
        _require_secure_connection(request)
        auth.rate_limit(request, "approve", 30)
        if not cloud or not cloud.accounts.approve_signup(token_digest(values.token)):
            raise HTTPException(410, "Invalid or expired approval link.")
        return {"approved": True}

    @app.post("/api/auth/login")
    def login(values: LoginInput, request: Request, response: Response):
        _require_secure_connection(request)
        auth.rate_limit(request, "login", 10)
        try:
            user = auth.password_operation(accounts.login, values.login_id, values.password)
        except InvalidCredentials as exc:
            raise HTTPException(401, "Incorrect login ID or password.") from exc
        auth.start_session(request, response, user["user_id"])
        return {"user": user}

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response):
        auth.end_session(request)
        response.delete_cookie(SESSION_COOKIE, path="/", httponly=True,
                               secure=vercel or request.url.scheme == "https", samesite="strict")
        return {"user": None}

    @app.put("/api/auth/master-password", dependencies=[Depends(auth.require_admin)])
    def change_master(values: MasterInput, request: Request):
        _require_secure_connection(request)
        if cloud:
            raise HTTPException(403, "The master password is unavailable for Supabase accounts.")
        auth.rate_limit(request, "master-change", 5)
        try:
            auth.password_operation(accounts.change_master, values.current_password, values.new_password)
        except InvalidMasterPassword as exc:
            raise HTTPException(403, "Incorrect master password.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"updated": True}

    return auth
