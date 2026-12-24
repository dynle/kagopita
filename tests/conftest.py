import pytest


@pytest.fixture(autouse=True)
def local_master(monkeypatch):
    monkeypatch.setenv("KAGOPITA_INITIAL_MASTER_PASSWORD", "fixture-master")


@pytest.fixture
def sign_in_admin():
    def sign_in(client):
        response = client.post("/api/auth/signup", json={
            "name": "Test admin", "login_id": "test-admin", "password": "test-admin-pass",
            "admin": True, "master_password": "fixture-master",
        })
        assert response.status_code == 201
        return client
    return sign_in
