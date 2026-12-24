import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from psycopg import connect, sql
from psycopg.conninfo import make_conninfo

from database.accounts import Accounts
from database.catalog import Catalog
from database.cloud import MEMBER_LIMIT_NOTICE, PHOTO_BUCKET, SITE_LIMIT_NOTICE, CloudStore, PrivatePhotos
from database.migrate_cloud import migrate
from database.models import ProductInput
from jev.client import JevClient
from web.app import create_app
from web.auth import SESSION_COOKIE
from web.images import CLOUD_UPLOAD_BYTES

PASSWORD = "test-password"
ITEM = ProductInput(name="Test milk", price_jpy=198, jan_code="00123456",
                    tax_category="reduced", category="Food")


@pytest.fixture
def cloud():
    server_dsn = os.getenv("KAGOPITA_TEST_POSTGRES")
    if not server_dsn:
        pytest.skip("Set KAGOPITA_TEST_POSTGRES to a local Postgres test server.")
    name = f"kagopita_test_{uuid4().hex}"
    with connect(server_dsn, autocommit=True) as conn:
        conn.execute(sql.SQL("create database {}").format(sql.Identifier(name)))
    dsn = make_conninfo(server_dsn, dbname=name)
    try:
        with connect(dsn) as conn:
            conn.execute(Path("database/cloud.sql").read_text())
        yield dsn
    finally:
        with connect(server_dsn, autocommit=True) as conn:
            conn.execute(sql.SQL("drop database {} with (force)").format(sql.Identifier(name)))


@pytest.fixture
def jpeg():
    output = io.BytesIO()
    Image.new("RGB", (16, 16), "ivory").save(output, "JPEG")
    return output.getvalue()


@pytest.fixture
def private_storage():
    objects = {}
    bucket = None

    def transport(request):
        nonlocal bucket
        assert request.headers["apikey"] == "sb_secret_mock"
        path = request.url.path.removeprefix("/storage/v1/")
        if path == "bucket" and request.method == "POST":
            assert b'"public":false' in request.content
            bucket = {"id": PHOTO_BUCKET, "public": False}
            return httpx.Response(200)
        if path == f"bucket/{PHOTO_BUCKET}":
            return httpx.Response(200, json=bucket) if bucket else httpx.Response(404)
        if path.startswith(f"object/authenticated/{PHOTO_BUCKET}/") and request.method == "GET":
            image = objects.get(path.rsplit("/", 1)[-1])
            return httpx.Response(200, content=image) if image else httpx.Response(404)
        assert path.startswith(f"object/{PHOTO_BUCKET}/") and request.method == "POST"
        assert request.headers["x-upsert"] == "false"
        assert bucket is not None
        name = path.rsplit("/", 1)[-1]
        if name in objects:
            return httpx.Response(409)
        objects[name] = request.content
        return httpx.Response(200)

    return httpx.MockTransport(transport), objects


def make_store(dsn, transport):
    return CloudStore(dsn, PrivatePhotos("https://storage.example.test", "sb_secret_mock", transport),
                      sslmode="disable")


def login(client, login_id, **kwargs):
    return client.post("/api/auth/login", json={"login_id": login_id, "password": PASSWORD}, **kwargs)


def test_migration_auth_photos_and_drafts_across_instances(cloud, jpeg, private_storage, tmp_path):
    transport, objects = private_storage
    local = Catalog(tmp_path)
    product = local.create(ITEM, jpeg)
    accounts = Accounts(tmp_path)
    admin = accounts.register(name="Test admin", login_id="Admin", password=PASSWORD,
                              admin=True, master_password="fixture-master")
    member = accounts.register(name="Test member", login_id="Member", password=PASSWORD,
                               admin=False, master_password="")
    rows = accounts._read()
    rows[1]["POINTS"] = "115"
    accounts._write(rows)
    store = make_store(cloud, transport)
    with store.photos.client, store.pool:
        assert migrate(store, tmp_path) == {"products_added": 1, "photos_added": 1, "accounts_added": 2}
        assert objects == {product.image_name: jpeg}
        with store.pool.connection() as conn:
            assert conn.execute("select account->>'PASSWORD' from kagopita.accounts where user_id = %s",
                                (admin["user_id"],)).fetchone()[0] == rows[0]["PASSWORD"]

    cloud_options = {"base_url": "https://kagopita.example.test"}
    files = {"photo": ("image.jpg", jpeg, "image/jpeg")}
    with TestClient(create_app(cloud=make_store(cloud, transport), vercel=True), **cloud_options) as first:
        forwarded = {"host": "internal", "x-forwarded-host": "kagopita.example.test",
                     "x-forwarded-proto": "https"}
        rejected = login(first, "admin", headers={**forwarded, "origin": "https://other.example.test"})
        assert rejected.status_code == 403
        response = login(first, "admin", headers={**forwarded, "origin": "https://kagopita.example.test"})
        assert response.json() == {"user": admin}
        assert "Secure" in response.headers["set-cookie"]
        assert "HttpOnly" in response.headers["set-cookie"]
        assert first.get(f"/api/products/{product.id}/photo").content == jpeg
        assert first.get("/api/status").json()["recognition_models"]["openjev"]["disabled"] is True
        assert first.get("/api/status").json()["photo_max_bytes"] == CLOUD_UPLOAD_BYTES
        assert first.post("/api/basket/recognize", data={"provider": "openjev"}, files=files).status_code == 403

        # An exact 4 MiB file exceeds the request limit once sent as multipart.
        heavy = {"photo": ("oversize.jpg", b"x" * CLOUD_UPLOAD_BYTES, "image/jpeg")}
        assert first.post("/api/basket/recognize", files=heavy).status_code == 413
        assert first.post("/api/products", files=heavy).status_code == 413
        assert first.put(f"/api/products/{product.id}/photo", files=heavy).status_code == 413
        assert first.post("/api/catalog/import/preview", files={"file": ("p.csv", b"", "text/csv")}).status_code == 200

        created = first.post("/api/products", data={**ITEM.model_dump(), "jan_code": "00000001"}, files=files)
        assert created.status_code == 201
        assert first.get("/api/catalog.csv").text.find("'00123456") != -1
        edited = first.patch(f"/api/products/{product.id}", json={**ITEM.model_dump(), "price_jpy": 220})
        assert edited.status_code == 200
        attached = first.put(f"/api/products/{product.id}/photo", files=files)
        assert attached.status_code == 200
        assert attached.json()["image_name"] != product.image_name
        csv = b"ITEM_JAN_CODE,ITEM_NAME,UNIT_PRICE,TAX_CATEGORY,ITEM_CATEGORY\n00123456,Milk,230,reduced,Food\n"
        preview = first.post("/api/catalog/import/preview", files={"file": ("p.csv", csv, "text/csv")}).json()
        assert preview["valid"] and preview["counts"]["update"] == 1
        cookies = first.cookies

    # A new application instance can read the old session and commit the old preview.
    with TestClient(create_app(cloud=make_store(cloud, transport), vercel=True), cookies=cookies, **cloud_options) as second:
        assert second.get("/api/auth/session").json() == {
            "user": admin, "admin_signup_enabled": False, "photo_max_bytes": CLOUD_UPLOAD_BYTES,
        }
        assert second.get(f"/api/products/{product.id}/photo").status_code == 200
        form = {"token": preview["token"]}
        assert second.post("/api/catalog/import/commit", data=form).status_code == 200
        assert second.post("/api/catalog/import/commit", data=form).status_code == 409
        assert second.post("/api/auth/logout").status_code == 200
        assert login(second, "member").json()["user"] == {**member, "points": 115}
        assert second.get(f"/api/products/{product.id}/photo").status_code == 403
        assert second.get("/api/catalog.csv").status_code == 403
        assert second.post("/api/catalog/import/preview", files={"file": ("p.csv", csv)}).status_code == 403
        assert second.put(f"/api/products/{product.id}/photo", files=files).status_code == 403
        assert second.post("/api/basket/quote", json={"items": [{"product_id": product.id, "quantity": 2}]}).json()["total_jpy"] == 460
        signup = {"name": "New person", "login_id": "new-user", "password": PASSWORD}
        assert second.post("/api/auth/signup", json={**signup, "admin": True, "master_password": "fixture-master"}).status_code == 403
        assert second.post("/api/auth/signup", json={**signup, "login_id": "Member"}).status_code == 409

    replay = make_store(cloud, transport)
    with replay.photos.client, replay.pool:
        assert migrate(replay, tmp_path) == {"products_added": 0, "photos_added": 0, "accounts_added": 0}
        current = {p.id: p for p in replay.catalog.list()}[product.id]
        assert current.price_jpy == 230 and current.image_name == attached.json()["image_name"]


def test_owner_approval_across_instances(cloud, private_storage, monkeypatch):
    transport, _ = private_storage
    mail = []
    monkeypatch.setenv("KAGOPITA_PUBLIC_URL", "https://site.example.test")
    monkeypatch.setenv("KAGOPITA_APPROVAL_EMAIL", "owner@example.test")
    monkeypatch.setenv("KAGOPITA_EMAIL_FROM", "signup@example.test")
    monkeypatch.setenv("RESEND_API_KEY", "test-only")

    def deliver(url, **kwargs):
        assert url == "https://api.resend.com/emails"
        mail.append(kwargs["json"])
        return httpx.Response(200, json={"id": "mock"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", deliver)
    options = {"base_url": "https://site.example.test"}
    signup = {"name": "<New>", "login_id": "new-user", "password": PASSWORD}
    with TestClient(create_app(cloud=make_store(cloud, transport), vercel=True), **options) as client:
        result = client.post("/api/auth/signup", json=signup)
        assert result.status_code == 202 and result.json() == {"pending": True}
        assert SESSION_COOKIE not in client.cookies
        assert login(client, "new-user").status_code == 401
        assert client.get("/api/status").status_code == 401
        assert client.post("/api/auth/signup", json={**signup, "login_id": "NEW-user"}).status_code == 409
        assert len(mail) == 1 and mail[0]["to"] == ["owner@example.test"]
        assert PASSWORD not in str(mail) and "&lt;New&gt;" in mail[0]["html"]
        token = mail[0]["html"].split('href="https://site.example.test/#approve=')[1].split('"')[0]
        assert token not in result.text
        with connect(cloud) as conn:
            stored = conn.execute("select token_hash, account from kagopita.pending_signups").fetchone()
            assert stored[0] != token and stored[1]["PASSWORD"].startswith("scrypt$")

    with TestClient(create_app(cloud=make_store(cloud, transport)), **options) as owner:
        path = "/api/auth/approve"
        assert owner.get(path).status_code == 405
        assert owner.post(path, json={"token": "x" * 43}).status_code == 410
        assert owner.post(path, json={"token": token}, headers={"Origin": "https://other.test"}).status_code == 403
        assert login(owner, "new-user").status_code == 401
        assert owner.post(path, json={"token": token}).status_code == 200
        assert owner.post(path, json={"token": token}).status_code == 410
        assert owner.get("/api/status").status_code == 401
        assert login(owner, "new-user").json()["user"]["role"] == "member"
        assert owner.get("/api/status").status_code == 200


def test_failed_delivery_and_expiry(cloud, private_storage, monkeypatch):
    transport, _ = private_storage
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    signup = {"name": "New", "login_id": "pending", "password": PASSWORD}
    with TestClient(create_app(cloud=make_store(cloud, transport)), base_url="https://testserver") as client:
        assert client.post("/api/auth/signup", json=signup).status_code == 503
        tokens = []
        monkeypatch.setattr("web.auth.send_approval", lambda name, login, token: tokens.append(token))
        assert client.post("/api/auth/signup", json=signup).status_code == 202
        with connect(cloud) as conn:
            conn.execute("update kagopita.pending_signups set expires_at = now()")
        assert client.post("/api/auth/approve", json={"token": tokens[0]}).status_code == 410
        assert login(client, "pending").status_code == 401
        assert client.post("/api/auth/signup", json=signup).status_code == 202


def test_cloud_limits_are_atomic_and_shared(cloud, private_storage):
    transport, _ = private_storage
    first, second = make_store(cloud, transport), make_store(cloud, transport)
    with first.photos.client, second.photos.client, first.pool, second.pool:
        stores = (first, second)
        with ThreadPoolExecutor(max_workers=12) as pool:
            result = list(pool.map(lambda i: stores[i % 2].reserve_recognition("member-one"), range(24)))
            assert sum(item.allowed for item in result) == 10
            assert sum(not item.allowed and item.notice == MEMBER_LIMIT_NOTICE for item in result) == 14
            assert sum(item.allowed and item.notice == MEMBER_LIMIT_NOTICE for item in result) == 1
            result = list(pool.map(lambda i: stores[i % 2].reserve_recognition(f"member-{i}"), range(35)))
            assert sum(item.allowed for item in result) == 20
            assert sum(not item.allowed and item.notice == SITE_LIMIT_NOTICE for item in result) == 15
            assert sum(item.allowed and item.notice == SITE_LIMIT_NOTICE for item in result) == 1
            result = list(pool.map(lambda i: stores[i % 2].allow_attempt("login", "192.0.2.1", 10, 60), range(24)))
            assert result.count(True) == 10
        with first.pool.connection() as conn:
            conn.execute("update kagopita.recognition_usage set day = day - 1")
            conn.execute("update kagopita.auth_attempts set expires_at = now() - interval '1 second'")
        assert second.reserve_recognition("member-one").allowed
        assert second.allow_attempt("login", "192.0.2.1", 10, 60)
        with first.pool.connection() as conn:
            assert conn.execute("""
                select count from kagopita.recognition_usage
                where subject = 'site' and day = (now() at time zone 'Asia/Tokyo')::date
                """).fetchone() == (1,)


@pytest.mark.parametrize("provider_status", [200, 503])
def test_recognition_reserves_once_before_hosted_call(cloud, jpeg, private_storage, tmp_path, provider_status):
    transport, _ = private_storage
    catalog = Catalog(tmp_path)
    product = catalog.create(ITEM, jpeg)
    accounts = Accounts(tmp_path)
    member = accounts.register(name="Test member", login_id="Member", password=PASSWORD, admin=False,
                               master_password="")
    initializer = make_store(cloud, transport)
    with initializer.photos.client, initializer.pool:
        migrate(initializer, tmp_path)
        with initializer.pool.connection() as conn:
            day = "(now() at time zone 'Asia/Tokyo')::date"
            conn.execute(f"insert into kagopita.recognition_usage values ({day}, 'site', 9), ({day}, %s, 9)",
                         (member["user_id"],))

    calls = []

    def hosted_request(request):
        calls.append(request)
        # A second connection already sees both reservations committed.
        with connect(cloud) as conn:
            totals = dict(conn.execute("select subject, count from kagopita.recognition_usage").fetchall())
            assert totals == {"site": 10, member["user_id"]: 10}
        if provider_status != 200:
            # A provider error still counts because the image was sent.
            return httpx.Response(provider_status)
        return httpx.Response(200, json={"model": "jev-test", "answers": {
            "visibility": {"type": "choice", "choice": "clear", "confidence": 1.0,
                           "probabilities": {"clear": 1.0, "review": 0.0}},
            product.id: {"type": "choice", "choice": "1", "confidence": 1.0,
                         "probabilities": {str(count): float(count == 1) for count in range(11)}
                         | {"uncertain": 0.0}},
        }})

    jev = JevClient("test-only", transport=httpx.MockTransport(hosted_request))
    with TestClient(create_app(recognizer=jev, cloud=make_store(cloud, transport), vercel=True),
                    base_url="https://kagopita.example.test") as client:
        assert login(client, "Member").status_code == 200
        assert client.post("/api/basket/recognize", files={"photo": ("broken.jpg", b"broken")}).status_code == 422
        files = {"photo": ("basket.jpg", jpeg, "image/jpeg")}
        last = client.post("/api/basket/recognize", files=files)
        assert last.status_code == provider_status
        if provider_status == 200:
            assert last.json()["recognition_limit"] == MEMBER_LIMIT_NOTICE
            assert last.json()["total_jpy"] == ITEM.price_jpy
        blocked = client.post("/api/basket/recognize", files=files)
        assert blocked.status_code == 429
        assert blocked.json()["detail"] == "Member daily recognition limit reached."
        assert len(calls) == 1
        assert client.post("/api/basket/quote", json={"items": [{"product_id": product.id, "quantity": 1}]}).status_code == 200


def test_mac_launcher_shares_catalog_with_vercel_and_keeps_openjev(
    cloud, jpeg, private_storage, tmp_path, monkeypatch,
):
    from jev.openjev import OpenJevClient
    from web.images import MAX_UPLOAD_BYTES

    transport, _ = private_storage
    catalog = Catalog(tmp_path)
    catalog.path.write_text(",".join(Catalog.fields) + "\n", encoding="utf-8")
    Accounts(tmp_path).register(name="Test admin", login_id="Admin", password=PASSWORD,
                                admin=True, master_password="fixture-master")
    initializer = make_store(cloud, transport)
    with initializer.photos.client, initializer.pool:
        migrate(initializer, tmp_path)

    def openjev_request(request):
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={})
        payload = json.loads(request.content)
        assert len(payload["images"]) == 2
        answers = {}
        for key, question in payload["questions"].items():
            choice = "clear" if key == "visibility" else "1"
            answers[key] = {"type": "choice", "choice": choice, "confidence": 1.0,
                            "probabilities": {option: float(option == choice) for option in question["criteria"]}}
        return httpx.Response(200, json={"model": payload["model"], "answers": answers})

    openjev = OpenJevClient("http://127.0.0.1:8080", transport=httpx.MockTransport(openjev_request))
    monkeypatch.setattr("web.app.openjev_from_env", lambda: openjev)
    monkeypatch.setenv("KAGOPITA_RECOGNIZER", "openjev")

    def cloud_from_env(*, require_config):
        assert require_config
        return make_store(cloud, transport)

    monkeypatch.setattr(CloudStore, "from_env", staticmethod(cloud_from_env))
    with TestClient(create_app(), base_url="http://127.0.0.1:8000", client=("127.0.0.1", 8001)) as mac:
        response = login(mac, "admin")
        assert response.status_code == 200
        assert "Secure" not in response.headers["set-cookie"]
        assert mac.get("/api/auth/session").json()["user"]["role"] == "admin"
        status = mac.get("/api/status").json()
        assert status["photo_max_bytes"] == MAX_UPLOAD_BYTES
        assert status["recognition_provider"] == "openjev"
        assert status["recognition_models"]["openjev"]["available"] is True
        files = {"photo": ("image.jpg", jpeg, "image/jpeg")}
        added = mac.post("/api/products", data=ITEM.model_dump(), files=files)
        assert added.status_code == 201
        result = mac.post("/api/basket/recognize", files=files)
        assert result.status_code == 200
        assert result.json()["source"] == "openjev"
        assert result.json()["total_jpy"] == ITEM.price_jpy

    with TestClient(create_app(cloud=make_store(cloud, transport), vercel=True),
                    base_url="https://kagopita.example.test") as deployed:
        assert login(deployed, "admin").status_code == 200
        assert deployed.get("/api/products").json() == [{**added.json(), "photo_ready": True}]
        assert deployed.get(f"/api/products/{added.json()['id']}/photo").status_code == 200

    with connect(cloud) as conn:
        assert conn.execute("select count(*) from kagopita.recognition_usage").fetchone() == (0,)
