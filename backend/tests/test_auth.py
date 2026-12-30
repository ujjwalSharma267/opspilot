from fastapi.testclient import TestClient

from app.main import app


def test_seeded_users_can_log_in_and_read_their_identity():
    with TestClient(app) as client:
        for email, password, role in [
            ("admin@opspilot.dev", "AdminDemo!2026", "admin"),
            ("engineer@opspilot.dev", "EngineerDemo!2026", "engineer"),
            ("viewer@opspilot.dev", "ViewerDemo!2026", "viewer"),
        ]:
            response = client.post(
                "/api/auth/login", json={"email": email, "password": password}
            )
            assert response.status_code == 200
            token = response.json()["access_token"]
            identity = client.get(
                "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
            )
            assert identity.status_code == 200
            assert identity.json()["role"] == role


def test_invalid_credentials_return_401():
    with TestClient(app) as client:
        response = client.post(
            "/api/auth/login",
            json={"email": "viewer@opspilot.dev", "password": "wrong-password"},
        )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_missing_token_returns_401_and_viewer_write_returns_403():
    with TestClient(app) as client:
        unauthenticated = client.get("/api/auth/me")
        login = client.post(
            "/api/auth/login",
            json={"email": "viewer@opspilot.dev", "password": "ViewerDemo!2026"},
        )
        token = login.json()["access_token"]
        forbidden = client.post(
            "/api/services",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "name": "Viewer Owned Service",
                "owner": "Ops",
                "environment": "dev",
                "health_status": "healthy",
            },
        )
    assert unauthenticated.status_code == 401
    assert forbidden.status_code == 403
