import pytest


@pytest.fixture
def sign_in_admin():
    def sign_in(client):
        response = client.post("/api/auth/signup", json={
            "name": "Test admin", "login_id": "test-admin", "password": "test-admin-pass",
            "admin": True, "master_password": "1234",
        })
        assert response.status_code == 201
        return client
    return sign_in
