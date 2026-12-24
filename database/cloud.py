"""Transactional stores for the hosted application."""

import os
import secrets
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

import httpx
from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from database.accounts import (
    DuplicateLogin, InvalidCredentials, _hash, _now,
    _public_user, _verify,
)
from database.catalog import CatalogChanged, apply_rows, export_products, preview_rows, validate_import_rows, version_of
from database.imports import parse_csv
from database.models import Product, ProductInput

PHOTO_BUCKET = "kagopita-products"
MEMBER_LIMIT = 10
SITE_LIMIT = 30
MEMBER_LIMIT_NOTICE = "Member daily recognition limit reached."
SITE_LIMIT_NOTICE = "Site daily recognition limit reached."


@dataclass(frozen=True)
class RecognitionReservation:
    allowed: bool = True
    notice: str | None = None


class PhotoUnavailable(OSError):
    pass


class PrivatePhotos:
    def __init__(self, url: str, key: str, transport=None):
        headers = {"apikey": key}
        if not key.startswith("sb_secret_"):
            headers["Authorization"] = f"Bearer {key}"
        self.client = httpx.Client(base_url=f"{url.rstrip('/')}/storage/v1/",
                                   headers=headers, timeout=15, transport=transport)

    def read(self, name: str) -> bytes:
        try:
            response = self.client.get(f"object/authenticated/{PHOTO_BUCKET}/{name}")
            response.raise_for_status()
        except httpx.HTTPError:
            raise PhotoUnavailable("Could not read the registered product photos.") from None
        return response.content

    def write(self, name: str, image: bytes, *, retry=False) -> None:
        try:
            response = self.client.post(f"object/{PHOTO_BUCKET}/{name}", content=image,
                                        headers={"Content-Type": "image/jpeg", "x-upsert": "false"})
            if retry and response.status_code in {400, 409} and self.read(name) == image:
                return
            response.raise_for_status()
        except httpx.HTTPError:
            raise PhotoUnavailable("Could not save the product photo.") from None

    def ensure_private_bucket(self) -> None:
        try:
            response = self.client.get(f"bucket/{PHOTO_BUCKET}")
            if response.status_code in {400, 404}:
                self.client.post("bucket", json={"id": PHOTO_BUCKET, "name": PHOTO_BUCKET,
                                                  "public": False}).raise_for_status()
                response = self.client.get(f"bucket/{PHOTO_BUCKET}")
            response.raise_for_status()
            if response.json().get("public") is not False:
                raise PhotoUnavailable("The product photo bucket must be private.")
        except httpx.HTTPError:
            raise PhotoUnavailable("Could not configure the private product photo bucket.") from None


class CloudStore:
    def __init__(self, dsn: str, photos: PrivatePhotos, *, sslmode="require"):
        self.pool = ConnectionPool(dsn, min_size=0, max_size=1, open=False, timeout=10,
                                   kwargs={"prepare_threshold": None, "connect_timeout": 5,
                                           "sslmode": sslmode})
        self.photos = photos
        self.catalog = CloudCatalog(self)
        self.accounts = CloudAccounts(self)
        self.imports = CloudDrafts(self)

    @classmethod
    def from_env(cls, *, require_config=False):
        names = ("KAGOPITA_DATABASE_URL", "KAGOPITA_SUPABASE_URL", "KAGOPITA_SUPABASE_SECRET_KEY")
        settings = {name: os.getenv(name, "").strip() for name in names}
        missing = [name for name, value in settings.items() if not value]
        if require_config and missing:
            raise RuntimeError("Configure Supabase in .env. Missing: " + ", ".join(missing))
        return cls(settings["KAGOPITA_DATABASE_URL"],
                   PrivatePhotos(settings["KAGOPITA_SUPABASE_URL"] or "https://unused.invalid",
                                 settings["KAGOPITA_SUPABASE_SECRET_KEY"]))

    @contextmanager
    def catalog_write(self):
        with self.pool.connection() as conn:
            # All writers serialize with CSV commits and the one-time migration.
            conn.execute("select pg_advisory_xact_lock(607156, 1)")
            yield conn

    def end_session(self, token_hash: str) -> None:
        with self.pool.connection() as conn:
            conn.execute("delete from kagopita.sessions where token_hash = %s", (token_hash,))

    def start_session(self, token_hash: str, user_id: str, seconds: int) -> None:
        with self.pool.connection() as conn:
            conn.execute("delete from kagopita.sessions where expires_at <= now()")
            conn.execute("insert into kagopita.sessions values (%s, %s, now() + make_interval(secs => %s))",
                         (token_hash, user_id, seconds))

    def session_user(self, token_hash: str) -> dict | None:
        with self.pool.connection() as conn:
            row = conn.execute("""
                select account from kagopita.sessions join kagopita.accounts using (user_id)
                where token_hash = %s and expires_at > now()
                """, (token_hash,)).fetchone()
        return _public_user(row[0]) if row else None

    def allow_attempt(self, action: str, ip: str, maximum: int, seconds: int) -> bool:
        with self.pool.connection() as conn:
            conn.execute("delete from kagopita.auth_attempts where expires_at <= now()")
            return conn.execute("""
                insert into kagopita.auth_attempts as a values (%s, %s, 1, now() + make_interval(secs => %s))
                on conflict (action, ip) do update
                set count = case when a.expires_at <= now() then 1 else a.count + 1 end,
                    expires_at = case when a.expires_at <= now() then excluded.expires_at else a.expires_at end
                where a.expires_at <= now() or a.count < %s
                returning count
                """, (action, ip, seconds, maximum)).fetchone() is not None

    def reserve_recognition(self, user_id: str) -> RecognitionReservation:
        # Serialize reservations and use the database clock after acquiring the lock.
        # Both increments commit together, or neither is applied.
        with self.pool.connection() as conn:
            conn.execute("select pg_advisory_xact_lock(607156, 2)")
            day = conn.execute("select (statement_timestamp() at time zone 'Asia/Tokyo')::date").fetchone()[0]
            counts = dict(conn.execute("""
                select subject, count from kagopita.recognition_usage
                where day = %s and subject in ('site', %s)
                """, (day, user_id)).fetchall())
            site_count = counts.get("site", 0)
            member_count = counts.get(user_id, 0)
            if site_count >= SITE_LIMIT:
                return RecognitionReservation(False, SITE_LIMIT_NOTICE)
            if member_count >= MEMBER_LIMIT:
                return RecognitionReservation(False, MEMBER_LIMIT_NOTICE)
            conn.execute("""
                insert into kagopita.recognition_usage as usage values (%s, 'site', 1), (%s, %s, 1)
                on conflict (day, subject) do update set count = usage.count + 1
                """, (day, day, user_id))
            conn.execute("delete from kagopita.recognition_usage where day < %s::date - 1", (day,))
        if site_count + 1 == SITE_LIMIT:
            return RecognitionReservation(notice=SITE_LIMIT_NOTICE)
        if member_count + 1 == MEMBER_LIMIT:
            return RecognitionReservation(notice=MEMBER_LIMIT_NOTICE)
        return RecognitionReservation()


class CloudCatalog:
    def __init__(self, store: CloudStore):
        self.store = store

    @staticmethod
    def rows(conn: Connection) -> list[Product]:
        return [Product.model_validate(row[0]) for row in conn.execute("""
            select product from kagopita.products order by product->>'created_at', id
            """)]

    @staticmethod
    def insert(conn: Connection, product: Product) -> None:
        conn.execute("insert into kagopita.products values (%s, %s, %s)",
                     (product.id, product.jan_code, Jsonb(product.model_dump())))

    @staticmethod
    def replace(conn: Connection, product: Product) -> None:
        conn.execute("update kagopita.products set jan_code = %s, product = %s where id = %s",
                     (product.jan_code, Jsonb(product.model_dump()), product.id))

    def list(self) -> list[Product]:
        with self.store.pool.connection() as conn:
            return self.rows(conn)

    def create(self, values: ProductInput, image: bytes) -> Product:
        product = Product(**values.model_dump(), id=uuid4().hex, image_name=f"{uuid4().hex}.jpg",
                          created_at=datetime.now(UTC).isoformat())
        with self.store.catalog_write() as conn:
            self.check_jan(conn, product.jan_code)
            self.insert(conn, product)
            self.store.photos.write(product.image_name, image)
        return product

    @staticmethod
    def check_jan(conn: Connection, jan: str, except_id="") -> None:
        if conn.execute("select 1 from kagopita.products where jan_code = %s and id <> %s",
                        (jan, except_id)).fetchone():
            raise ValueError("This JAN is already registered.")

    @staticmethod
    def get(conn: Connection, product_id: str) -> Product:
        row = conn.execute("select product from kagopita.products where id = %s", (product_id,)).fetchone()
        if not row:
            raise KeyError(product_id)
        return Product.model_validate(row[0])

    def update(self, product_id: str, values: ProductInput) -> Product:
        with self.store.catalog_write() as conn:
            self.check_jan(conn, values.jan_code, product_id)
            product = self.get(conn, product_id)
            updated = Product(**{**product.model_dump(), **values.model_dump()})
            self.replace(conn, updated)
        return updated

    def attach_photo(self, product_id: str, image: bytes) -> Product:
        with self.store.catalog_write() as conn:
            product = self.get(conn, product_id)
            updated = product.model_copy(update={"image_name": f"{uuid4().hex}.jpg"})
            self.replace(conn, updated)
            self.store.photos.write(updated.image_name, image)
        return updated

    @staticmethod
    def has_photo(product: Product) -> bool:
        # The row only points to a photo after Storage accepts the upload.
        return bool(product.image_name)

    def read_photo(self, name: str) -> bytes:
        return self.store.photos.read(name)

    def export(self) -> str:
        return export_products(self.list())


class CloudAccounts:
    def __init__(self, store: CloudStore):
        self.store = store

    @staticmethod
    def insert(conn: Connection, row: dict) -> bool:
        return conn.execute("""
            insert into kagopita.accounts values (%s, %s, %s) on conflict do nothing returning user_id
            """, (row["USER_ID"], row["LOGIN_ID"].casefold(), Jsonb(row))).fetchone() is not None

    def request_signup(self, name: str, login_id: str, password: str, token_hash: str) -> None:
        now = _now()
        row = {
            "USER_ID": uuid4().hex, "LOGIN_ID": login_id, "PASSWORD": _hash(password),
            "NAME": name, "POINTS": "0", "ROLE": "member",
            "CREATED_AT": now, "UPDATED_AT": now, "LAST_LOGIN_AT": "",
        }
        key = login_id.casefold()
        with self.store.pool.connection() as conn:
            conn.execute("delete from kagopita.pending_signups where expires_at <= now()")
            if not conn.execute("""
                insert into kagopita.pending_signups
                select %s, %s, %s, now() + interval '24 hours'
                where not exists (select 1 from kagopita.accounts where login_key = %s)
                on conflict do nothing returning login_key
                """, (key, token_hash, Jsonb(row), key)).fetchone():
                raise DuplicateLogin

    def cancel_signup(self, token_hash: str) -> None:
        with self.store.pool.connection() as conn:
            conn.execute("delete from kagopita.pending_signups where token_hash = %s", (token_hash,))

    def approve_signup(self, token_hash: str) -> bool:
        with self.store.pool.connection() as conn:
            pending = conn.execute("""
                delete from kagopita.pending_signups
                where token_hash = %s and expires_at > now() returning account
                """, (token_hash,)).fetchone()
            return bool(pending and self.insert(conn, pending[0]))

    def login(self, login_id: str, password: str) -> dict:
        with self.store.pool.connection() as conn:
            result = conn.execute("select account from kagopita.accounts where login_key = %s",
                                  (login_id.casefold(),)).fetchone()
        row = result[0] if result else None
        if not _verify(password, row["PASSWORD"] if row else None) or row is None:
            raise InvalidCredentials
        now = _now()
        with self.store.pool.connection() as conn:
            result = conn.execute("""
                update kagopita.accounts set account = account || %s
                where user_id = %s returning account
                """, (Jsonb({"UPDATED_AT": now, "LAST_LOGIN_AT": now}), row["USER_ID"])).fetchone()
        if result is None:
            raise InvalidCredentials
        return _public_user(result[0])


class CloudDrafts:
    def __init__(self, store: CloudStore):
        self.store = store

    def prepare(self, content: bytes, user_id: str) -> dict:
        values, encoding = parse_csv(content)
        token = secrets.token_urlsafe(24)
        with self.store.catalog_write() as conn:
            preview = preview_rows(self.store.catalog.rows(conn), values, self.store.catalog.has_photo)
            conn.execute("delete from kagopita.import_drafts where expires_at <= now()")
            conn.execute("""
                delete from kagopita.import_drafts where token in (
                    select token from kagopita.import_drafts where user_id = %s
                    order by expires_at desc, token offset 7
                )
                """, (user_id,))
            conn.execute("""
                insert into kagopita.import_drafts values (%s, %s, %s, %s, now() + interval '10 minutes')
                """, (token, user_id, preview.pop("catalog_version"),
                      Jsonb([value.model_dump() for value in values])))
        return {**preview, "token": token, "encoding": encoding, "expires_in_seconds": 600}

    def commit(self, token: str, user_id: str) -> dict:
        with self.store.catalog_write() as conn:
            draft = conn.execute("""
                delete from kagopita.import_drafts where token = %s and user_id = %s and expires_at > now()
                returning catalog_version, rows
                """, (token, user_id)).fetchone()
            if not draft:
                raise ValueError("This preview has expired or was already applied. Preview the CSV again.")
            products = self.store.catalog.rows(conn)
            if version_of(products) != draft[0]:
                raise CatalogChanged("The catalog has changed since the preview. Preview the CSV again.")
            before = {product.id: product for product in products}
            values = [ProductInput.model_validate(value) for value in draft[1]]
            validate_import_rows(values)
            preview = preview_rows(products, values, self.store.catalog.has_photo)
            apply_rows(products, values)
            for product in products:
                if product.id not in before:
                    self.store.catalog.insert(conn, product)
                elif product != before[product.id]:
                    self.store.catalog.replace(conn, product)
        return {"counts": preview["counts"], "backup_name": None}
