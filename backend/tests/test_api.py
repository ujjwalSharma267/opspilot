import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test.db")
os.environ.setdefault("JWT_SECRET", "test-secret-key-long-enough-for-tests")
os.environ.setdefault("AI_MODE", "mock")

from fastapi.testclient import TestClient
import pytest
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def auth(client, email="engineer@opspilot.dev", password="EngineerDemo!2026"):
    response = client.post(
        "/api/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_incident_lifecycle_ai_and_mttr(client):
    headers = auth(client)
    services = client.get("/api/services", headers=headers).json()["items"]
    created = client.post(
        "/api/incidents",
        headers=headers,
        json={
            "title": "Checkout API elevated latency",
            "description": "p95 latency increased after a release; checkout requests are slow.",
            "severity": "SEV2",
            "service_id": services[0]["id"],
            "assignee": "on-call",
        },
    )
    assert created.status_code == 200
    incident_id = created.json()["id"]
    draft = client.post(
        f"/api/incidents/{incident_id}/ai-summary",
        headers=headers,
        json={"type": "summary"},
    )
    assert draft.status_code == 200 and draft.json()["mode"] == "mock"
    assert draft.json()["type"] == "summary" and "summary" in draft.json()
    postmortem = client.post(
        f"/api/incidents/{incident_id}/ai-summary",
        headers=headers,
        json={"type": "postmortem"},
    )
    assert (
        postmortem.status_code == 200
        and postmortem.json()["postmortem"]["action_items"]
    )
    comment = client.post(
        f"/api/incidents/{incident_id}/comments",
        headers=headers,
        json={"message": "Checked application logs."},
    )
    assert comment.status_code == 200
    assert (
        client.patch(
            f"/api/incidents/{incident_id}/status",
            headers=headers,
            json={"status": "investigating", "message": "Triage started"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/incidents/{incident_id}/status",
            headers=headers,
            json={"status": "closed", "message": "Skip transition"},
        ).status_code
        == 422
    )
    resolved = client.patch(
        f"/api/incidents/{incident_id}/status",
        headers=headers,
        json={"status": "resolved", "message": "Mitigation verified"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["mttr_minutes"] is not None
    assert len(resolved.json()["timeline"]) >= 3
    closed = client.patch(
        f"/api/incidents/{incident_id}", headers=headers, json={"status": "closed"}
    )
    assert closed.status_code == 200 and closed.json()["closed_at"] is not None


def test_viewer_cannot_mutate_and_can_read_dashboard(client):
    headers = auth(client, "viewer@opspilot.dev", "ViewerDemo!2026")
    assert client.get("/api/dashboard", headers=headers).status_code == 200
    service_id = client.get("/api/services", headers=headers).json()["items"][0]["id"]
    assert (
        client.post(
            "/api/deployments",
            headers=headers,
            json={
                "service_id": service_id,
                "version": "abc123",
                "environment": "staging",
                "status": "succeeded",
            },
        ).status_code
        == 403
    )


def test_invalid_incident_payload_returns_consistent_422(client):
    response = client.post(
        "/api/incidents",
        headers=auth(client),
        json={"title": "x", "description": "x", "severity": "SEV9", "service_id": 999},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_admin_can_manage_users(client):
    headers = auth(client, "admin@opspilot.dev", "AdminDemo!2026")
    response = client.post(
        "/api/users",
        headers=headers,
        json={
            "email": "new.viewer@opspilot.dev",
            "name": "New Viewer",
            "password": "ViewerPassword!2026",
            "role": "viewer",
        },
    )
    assert response.status_code == 201
    assert response.json()["role"] == "viewer"


def test_admin_service_crud_and_deployment_history(client):
    headers = auth(client, "admin@opspilot.dev", "AdminDemo!2026")
    service = client.post(
        "/api/services",
        headers=headers,
        json={
            "name": "QA Integration Service",
            "owner": "QA",
            "environment": "staging",
            "health_status": "healthy",
        },
    )
    assert service.status_code == 200
    service_id = service.json()["id"]
    assert (
        client.get(f"/api/services/{service_id}", headers=headers).json()["environment"]
        == "staging"
    )
    updated = client.patch(
        f"/api/services/{service_id}",
        headers=headers,
        json={
            "name": "QA Integration Service",
            "owner": "Platform QA",
            "environment": "staging",
            "health_status": "degraded",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["health"] == "degraded"
    deployment = client.post(
        "/api/deployments",
        headers=headers,
        json={
            "service_id": service_id,
            "version": "abc1234",
            "environment": "staging",
            "status": "succeeded",
        },
    )
    assert deployment.status_code == 200
    history = client.get(f"/api/deployments?service_id={service_id}", headers=headers)
    assert history.status_code == 200
    assert history.json()["total"] == 1
    deleted = client.delete(f"/api/services/{service_id}", headers=headers)
    assert (
        deleted.status_code == 409
    )  # service has a deployment history / referential integrity is preserved


def test_patch_endpoints_accept_partial_updates_and_clear_assignees(client):
    headers = auth(client, "admin@opspilot.dev", "AdminDemo!2026")
    service = client.get("/api/services", headers=headers).json()["items"][0]
    updated_service = client.patch(
        f"/api/services/{service['id']}",
        headers=headers,
        json={"health": "down"},
    )
    assert updated_service.status_code == 200
    assert updated_service.json()["health"] == "down"

    assignee_id = client.get("/api/users/assignees", headers=headers).json()[0]["id"]
    incident = client.post(
        "/api/incidents",
        headers=headers,
        json={
            "title": "Clear assignee test",
            "description": "Verify partial edit and assignee removal.",
            "service_id": service["id"],
            "assignee_id": assignee_id,
        },
    ).json()
    cleared = client.patch(
        f"/api/incidents/{incident['id']}",
        headers=headers,
        json={"assignee_id": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["assignee_id"] is None
    assert cleared.json()["assignee"] is None


def test_user_list_is_paginated_and_admin_can_patch_user(client):
    headers = auth(client, "admin@opspilot.dev", "AdminDemo!2026")
    created = client.post(
        "/api/users",
        headers=headers,
        json={
            "email": "patch.user@opspilot.dev",
            "name": "Patch User",
            "password": "StrongPassword!2026",
            "role": "engineer",
        },
    )
    assert created.status_code == 201
    listed = client.get("/api/users?page=1&size=2", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["size"] == 2
    assert listed.json()["total"] >= 4

    updated = client.patch(
        f"/api/users/{created.json()['id']}",
        headers=headers,
        json={"name": "Updated User", "role": "viewer"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Updated User"
    assert updated.json()["role"] == "viewer"
