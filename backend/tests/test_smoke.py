import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test.db")
os.environ.setdefault("JWT_SECRET", "test-secret-key-long-enough-for-tests")
os.environ.setdefault("AI_MODE", "mock")

import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_seeded_login_and_rbac(client):
    response = client.post(
        "/api/auth/login",
        json={"email": "viewer@opspilot.dev", "password": "ViewerDemo!2026"},
    )
    assert response.status_code == 200
    token = response.json()["access_token"]
    denied = client.post(
        "/api/services",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Nope Service",
            "owner": "QA",
            "environment": "staging",
            "health_status": "healthy",
        },
    )
    assert denied.status_code == 403
