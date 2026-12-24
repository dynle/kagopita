import csv

from fastapi.testclient import TestClient

from web.app import create_app
from web.auth import SESSION_COOKIE

MEMBER = {"name": "山田 花子", "login_id": "hanako", "password": "test-member-pass"}


def test_accounts_store_hashes_and_revoke_old_sessions(tmp_path):
    with TestClient(create_app(tmp_path), base_url="https://testserver") as client:
        assert client.get("/api/auth/session").json() == {"user": None}
        assert client.get("/api/products").status_code == 401
        assert client.post("/api/basket/quote", json={"items": []}).status_code == 401
        signed_up = client.post("/api/auth/signup", json=MEMBER)
        assert signed_up.status_code == 201
        user = signed_up.json()["user"]
        assert user == {"user_id": user["user_id"], "name": "山田 花子", "login_id": "hanako",
                        "points": 0, "role": "member"}
        cookie = signed_up.headers["set-cookie"].lower()
        assert all(attribute in cookie for attribute in ("httponly", "secure", "samesite=strict"))
        assert client.get("/api/auth/session").json() == {"user": user}
        assert client.get("/api/products").status_code == 200
        assert client.post("/api/basket/quote", json={"items": []}).status_code == 200
        assert client.get("/api/catalog.csv").status_code == 403
        assert client.patch("/api/products/anything", json={
            "jan_code": "12345678", "name": "Milk", "price_jpy": 100,
            "category": "乳製品", "tax_category": "reduced",
        }).status_code == 403

        with (tmp_path / "users.csv").open(encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            assert reader.fieldnames == ["USER_ID", "LOGIN_ID", "PASSWORD", "NAME", "POINTS", "ROLE",
                                         "CREATED_AT", "UPDATED_AT", "LAST_LOGIN_AT"]
            first = next(reader)
            assert first["PASSWORD"].startswith("scrypt$")
            assert MEMBER["password"] not in first["PASSWORD"]
            assert len(list(reader)) == 0

        assert client.post("/api/auth/signup", json={**MEMBER, "login_id": "HANAKO"}).status_code == 409
        original_cookie = client.cookies[SESSION_COOKIE]
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/api/status", headers={"Cookie": f"{SESSION_COOKIE}={original_cookie}"}).status_code == 401
        assert client.post("/api/auth/login", json={"login_id": "hanako", "password": "wrong"}).status_code == 401
        login = client.post("/api/auth/login", json={"login_id": "HANAKO", "password": MEMBER["password"]})
        assert login.json() == {"user": user}
        assert client.cookies[SESSION_COOKIE] != original_cookie
        with (tmp_path / "users.csv").open(encoding="utf-8") as handle:
            updated = next(csv.DictReader(handle))
            assert updated["LAST_LOGIN_AT"] > first["LAST_LOGIN_AT"]
            assert updated["CREATED_AT"] == first["CREATED_AT"]


def test_local_admin_signup_requires_configuration(tmp_path, monkeypatch):
    monkeypatch.delenv("KAGOPITA_INITIAL_MASTER_PASSWORD")
    with TestClient(create_app(tmp_path), base_url="https://testserver") as client:
        assert client.post("/api/auth/signup", json={**MEMBER, "admin": True}).status_code == 403


def test_only_admin_can_rotate_master_and_old_value_stops_working(tmp_path, sign_in_admin):
    app = create_app(tmp_path)
    with TestClient(app, base_url="https://testserver") as admin, TestClient(app, base_url="https://testserver") as member:
        assert member.post("/api/auth/signup", json=MEMBER).status_code == 201
        change = {"current_password": "fixture-master", "new_password": "new-master-secret"}
        assert member.put("/api/auth/master-password", json=change).status_code == 403
        unauthorized = {**MEMBER, "login_id": "new-admin", "admin": True, "master_password": "bad"}
        assert member.post("/api/auth/signup", json=unauthorized).status_code == 403
        sign_in_admin(admin)
        assert admin.get("/api/catalog.csv").status_code == 200
        assert admin.put("/api/auth/master-password", json={**change, "current_password": "wrong"}).status_code == 403
        assert admin.put("/api/auth/master-password", json=change).status_code == 200
        assert change["new_password"] not in (tmp_path / "admin-master.hash").read_text()

    with TestClient(create_app(tmp_path), base_url="https://testserver") as restarted:
        payload = {**MEMBER, "login_id": "new-admin", "admin": True}
        assert restarted.post("/api/auth/signup", json={**payload, "master_password": "fixture-master"}).status_code == 403
        created = restarted.post("/api/auth/signup", json={**payload, "master_password": change["new_password"]})
        assert created.status_code == 201 and created.json()["user"]["role"] == "admin"


def test_rejects_insecure_signup_and_does_not_echo_invalid_password(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        assert client.post("/api/auth/signup", json=MEMBER).status_code == 403
    with TestClient(create_app(tmp_path), base_url="https://testserver") as client:
        response = client.post("/api/auth/signup", json={**MEMBER, "password": "secret"})
        assert response.status_code == 422
        assert "secret" not in response.text
