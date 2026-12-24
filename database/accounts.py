"""Private CSV account storage for the single-process Kagopita server."""

from __future__ import annotations

import csv
import hashlib
import hmac
import os
import secrets
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4

USER_FIELDS = (
    "USER_ID", "LOGIN_ID", "PASSWORD", "NAME", "POINTS", "ROLE",
    "CREATED_AT", "UPDATED_AT", "LAST_LOGIN_AT",
)


class DuplicateLogin(ValueError):
    pass


class InvalidCredentials(ValueError):
    pass


class InvalidMasterPassword(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**17, r=8, p=1,
                          dklen=32, maxmem=256 * 1024 * 1024)


def _hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${salt.hex()}${_derive(password, salt).hex()}"


def _verify(password: str, stored: str | None) -> bool:
    # Unknown accounts still incur one password derivation.
    if stored is None:
        _derive(password, bytes(16))
        return False
    method, salt, digest = stored.split("$")
    if method != "scrypt":
        raise ValueError("Invalid password hash format.")
    return hmac.compare_digest(_derive(password, bytes.fromhex(salt)), bytes.fromhex(digest))


def _public_user(row: dict[str, str]) -> dict:
    return {
        "user_id": row["USER_ID"], "login_id": row["LOGIN_ID"], "name": row["NAME"],
        "points": int(row["POINTS"]), "role": row["ROLE"],
    }


class Accounts:
    def __init__(self, directory: Path):
        self.directory = directory
        self.path = directory / "users.csv"
        self.master_path = directory / "admin-master.hash"
        self.lock = RLock()

    def _read(self) -> list[dict[str, str]]:
        if not self.path.exists():
            return []
        with self.path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if tuple(reader.fieldnames or ()) != USER_FIELDS:
                raise ValueError("Invalid user CSV header.")
            return list(reader)

    @staticmethod
    def _replace(path: Path, write) -> None:
        # NamedTemporaryFile creates a private file before atomic replacement.
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                             dir=path.parent, delete=False) as handle:
                temp_path = Path(handle.name)
                write(handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def _write(self, rows: list[dict[str, str]]) -> None:
        def write(handle):
            writer = csv.DictWriter(handle, fieldnames=USER_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        self._replace(self.path, write)

    def _master_matches(self, password: str) -> bool:
        try:
            stored = self.master_path.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            initial = os.getenv("KAGOPITA_INITIAL_MASTER_PASSWORD", "")
            return bool(initial) and hmac.compare_digest(password.encode(), initial.encode())
        return _verify(password, stored)

    def register(self, *, name: str, login_id: str, password: str,
                 admin: bool, master_password: str) -> dict:
        with self.lock:
            rows = self._read()
            if admin and not self._master_matches(master_password):
                raise InvalidMasterPassword
            if any(row["LOGIN_ID"].casefold() == login_id.casefold() for row in rows):
                raise DuplicateLogin
            now = _now()
            row = {
                "USER_ID": uuid4().hex, "LOGIN_ID": login_id, "PASSWORD": _hash(password),
                "NAME": name, "POINTS": "0", "ROLE": "admin" if admin else "member",
                "CREATED_AT": now, "UPDATED_AT": now, "LAST_LOGIN_AT": now,
            }
            self._write([*rows, row])
            return _public_user(row)

    def login(self, login_id: str, password: str) -> dict:
        with self.lock:
            rows = self._read()
            row = next((row for row in rows if row["LOGIN_ID"].casefold() == login_id.casefold()), None)
            if not _verify(password, row["PASSWORD"] if row else None) or row is None:
                raise InvalidCredentials
            now = _now()
            row["UPDATED_AT"] = row["LAST_LOGIN_AT"] = now
            self._write(rows)
            return _public_user(row)

    def find_user(self, user_id: str) -> dict | None:
        with self.lock:
            for row in self._read():
                if row["USER_ID"] == user_id:
                    return _public_user(row)
        return None

    def change_master(self, current: str, replacement: str) -> None:
        with self.lock:
            if not self._master_matches(current):
                raise InvalidMasterPassword
            if current == replacement:
                raise ValueError("Use a different master password.")
            stored = _hash(replacement)
            self._replace(self.master_path, lambda handle: handle.write(stored + "\n"))
