import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test.db")
os.environ.setdefault("JWT_SECRET", "test-secret-key-long-enough-for-tests")
os.environ.setdefault("AI_MODE", "mock")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.main import app, startup
from app.models import User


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


def test_metrics_route_and_request_id_are_available(client):
    response = client.get("/metrics", headers={"X-Request-ID": "metrics-check"})

    assert response.status_code == 200
    assert "opspilot_http_requests_total" in response.text
    assert response.headers["x-request-id"] == "metrics-check"


def test_demo_accounts_are_not_seeded_when_disabled(monkeypatch):
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    monkeypatch.setenv("SEED_DEMO_DATA", "false")

    startup()

    with SessionLocal() as db:
        assert db.scalar(select(User.id)) is None
