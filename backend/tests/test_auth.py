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


def test_viewer_is_denied_every_admin_and_engineer_write_route():
    with TestClient(app) as client:
        admin_login = client.post(
            "/api/auth/login",
            json={"email": "admin@opspilot.dev", "password": "AdminDemo!2026"},
        ).json()
        admin_headers = {"Authorization": f"Bearer {admin_login['access_token']}"}
        viewer_login = client.post(
            "/api/auth/login",
            json={"email": "viewer@opspilot.dev", "password": "ViewerDemo!2026"},
        ).json()
        viewer_headers = {"Authorization": f"Bearer {viewer_login['access_token']}"}
        service_id = client.get("/api/services", headers=admin_headers).json()["items"][
            0
        ]["id"]
        incident = client.post(
            "/api/incidents",
            headers=admin_headers,
            json={
                "title": "RBAC write matrix",
                "description": "Create a resource to check every write route.",
                "service_id": service_id,
            },
        ).json()
        user_id = client.get("/api/users", headers=admin_headers).json()["items"][0][
            "id"
        ]
        incident_id = incident["id"]

        denied_responses = [
            client.get("/api/users", headers=viewer_headers),
            client.get("/api/users/assignees", headers=viewer_headers),
            client.post(
                "/api/users",
                headers=viewer_headers,
                json={
                    "email": "blocked@opspilot.dev",
                    "name": "Blocked User",
                    "password": "StrongPassword!2026",
                },
            ),
            client.patch(
                f"/api/users/{user_id}",
                headers=viewer_headers,
                json={"role": "viewer"},
            ),
            client.post(
                "/api/services",
                headers=viewer_headers,
                json={"name": "Blocked Service", "owner": "Ops"},
            ),
            client.patch(
                f"/api/services/{service_id}",
                headers=viewer_headers,
                json={"health": "down"},
            ),
            client.delete(f"/api/services/{service_id}", headers=viewer_headers),
            client.post(
                "/api/incidents",
                headers=viewer_headers,
                json={
                    "title": "Blocked incident",
                    "description": "Viewers must not create incidents.",
                    "service_id": service_id,
                },
            ),
            client.patch(
                f"/api/incidents/{incident_id}",
                headers=viewer_headers,
                json={"title": "Blocked update"},
            ),
            client.patch(
                f"/api/incidents/{incident_id}/status",
                headers=viewer_headers,
                json={"status": "investigating"},
            ),
            client.post(
                f"/api/incidents/{incident_id}/events",
                headers=viewer_headers,
                json={"body": "Blocked comment"},
            ),
            client.post(
                f"/api/incidents/{incident_id}/ai-summary",
                headers=viewer_headers,
                json={"type": "summary"},
            ),
            client.post(
                "/api/deployments",
                headers=viewer_headers,
                json={
                    "service_id": service_id,
                    "version": "v1",
                    "environment": "prod",
                },
            ),
        ]

    assert [response.status_code for response in denied_responses] == [403] * len(
        denied_responses
    )
