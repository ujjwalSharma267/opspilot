from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.main import app


def _login(client, email, password):
    response = client.post(
        "/api/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200
    return response.json()


def test_refresh_token_rotation_and_reuse_detection():
    with TestClient(app) as client:
        first = _login(client, "engineer@opspilot.dev", "EngineerDemo!2026")
        assert "refresh_token" in first

        rotated = client.post(
            "/api/auth/refresh", json={"refresh_token": first["refresh_token"]}
        )
        assert rotated.status_code == 200
        rotated_body = rotated.json()
        assert rotated_body["refresh_token"] != first["refresh_token"]

        # Reusing the old rotated token must revoke the entire family.
        reused = client.post(
            "/api/auth/refresh", json={"refresh_token": first["refresh_token"]}
        )
        assert reused.status_code == 401

        # The newest token in the compromised family is now revoked too.
        after_reuse = client.post(
            "/api/auth/refresh", json={"refresh_token": rotated_body["refresh_token"]}
        )
        assert after_reuse.status_code == 401

        # Logout cleanly revokes a fresh session.
        fresh = _login(client, "viewer@opspilot.dev", "ViewerDemo!2026")
        logout = client.post(
            "/api/auth/logout", json={"refresh_token": fresh["refresh_token"]}
        )
        assert logout.status_code == 200
        assert (
            client.post(
                "/api/auth/refresh", json={"refresh_token": fresh["refresh_token"]}
            ).status_code
            == 401
        )


def test_audit_log_records_mutations_and_is_admin_only():
    with TestClient(app) as client:
        admin = _login(client, "admin@opspilot.dev", "AdminDemo!2026")
        engineer = _login(client, "engineer@opspilot.dev", "EngineerDemo!2026")
        viewer = _login(client, "viewer@opspilot.dev", "ViewerDemo!2026")

        admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
        eng_headers = {"Authorization": f"Bearer {engineer['access_token']}"}
        viewer_headers = {"Authorization": f"Bearer {viewer['access_token']}"}

        service_id = client.get("/api/services", headers=eng_headers).json()["items"][
            0
        ]["id"]
        created = client.post(
            "/api/incidents",
            headers=eng_headers,
            json={
                "title": "Audit verification incident",
                "description": "Ensure audit log records incident creation.",
                "severity": "SEV2",
                "service_id": service_id,
            },
        )
        assert created.status_code == 200

        assert client.get("/api/audit-logs", headers=eng_headers).status_code == 403
        assert client.get("/api/audit-logs", headers=viewer_headers).status_code == 403

        logs = client.get("/api/audit-logs?size=50", headers=admin_headers)
        assert logs.status_code == 200
        actions = {item["action"] for item in logs.json()["items"]}
        assert "auth.login" in actions
        assert "incident.create" in actions


def test_dashboard_cache_hit_and_invalidation_on_mutation():
    with TestClient(app) as client:
        admin = _login(client, "admin@opspilot.dev", "AdminDemo!2026")
        headers = {"Authorization": f"Bearer {admin['access_token']}"}

        first = client.get("/api/dashboard", headers=headers)
        assert first.status_code == 200
        assert first.headers["x-cache"] == "miss"

        second = client.get("/api/dashboard", headers=headers)
        assert second.status_code == 200
        assert second.headers["x-cache"] == "hit"

        service_id = client.get("/api/services", headers=headers).json()["items"][0][
            "id"
        ]
        client.post(
            "/api/incidents",
            headers=headers,
            json={
                "title": "Cache invalidation incident",
                "description": "Creating an incident must invalidate dashboard cache.",
                "severity": "SEV1",
                "service_id": service_id,
            },
        )

        third = client.get("/api/dashboard", headers=headers)
        assert third.status_code == 200
        assert third.headers["x-cache"] == "miss"


def test_async_ai_job_lifecycle_and_rbac():
    with TestClient(app) as client:
        engineer = _login(client, "engineer@opspilot.dev", "EngineerDemo!2026")
        viewer = _login(client, "viewer@opspilot.dev", "ViewerDemo!2026")
        eng_headers = {"Authorization": f"Bearer {engineer['access_token']}"}
        viewer_headers = {"Authorization": f"Bearer {viewer['access_token']}"}

        service_id = client.get("/api/services", headers=eng_headers).json()["items"][
            0
        ]["id"]
        incident_id = client.post(
            "/api/incidents",
            headers=eng_headers,
            json={
                "title": "Async AI job incident",
                "description": "Verify background AI draft generation.",
                "severity": "SEV3",
                "service_id": service_id,
            },
        ).json()["id"]

        denied = client.post(
            f"/api/incidents/{incident_id}/ai-summary/jobs",
            headers=viewer_headers,
            json={"type": "summary"},
        )
        assert denied.status_code == 403

        queued = client.post(
            f"/api/incidents/{incident_id}/ai-summary/jobs",
            headers=eng_headers,
            json={"type": "summary"},
        )
        assert queued.status_code == 202
        job_id = queued.json()["job_id"]

        # TestClient executes FastAPI BackgroundTasks synchronously before returning.
        polled = client.get(f"/api/ai-jobs/{job_id}", headers=eng_headers)
        assert polled.status_code == 200
        assert polled.json()["status"] == "completed"
        assert polled.json()["result"]["mode"] == "mock"
        assert "Async AI job incident" in polled.json()["result"]["summary"]

        assert (
            client.get("/api/ai-jobs/does-not-exist", headers=eng_headers).status_code
            == 404
        )


def test_audit_and_refresh_migration_upgrade_and_downgrade(tmp_path, monkeypatch):
    database_url = f"sqlite:///{(tmp_path / 'bonus.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

    command.upgrade(config, "head")
    engine = create_engine(database_url)
    tables = set(inspect(engine).get_table_names())
    assert "audit_logs" in tables
    assert "refresh_tokens" in tables

    command.downgrade(config, "0004_uuid_data_model")
    tables_after = set(inspect(engine).get_table_names())
    assert "audit_logs" not in tables_after
    assert "refresh_tokens" not in tables_after
    engine.dispose()
