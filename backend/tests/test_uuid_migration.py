from datetime import datetime, timezone
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_uuid_migration_preserves_core_records(tmp_path, monkeypatch):
    database_url = f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "0003_core_api")

    engine = create_engine(database_url)
    now = datetime.now(timezone.utc)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (id, email, name, password_hash, role, is_active) "
                "VALUES (1, 'admin@example.dev', 'Admin Example', 'hash', 'admin', 1)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO services (id, name, owner, environment, repo_url, health_status, created_at, updated_at) "
                "VALUES (1, 'Billing', 'Platform', 'production', NULL, 'healthy', :now, :now)"
            ),
            {"now": now},
        )
        connection.execute(
            text(
                "INSERT INTO incidents (id, title, description, severity, status, service_id, assignee, created_by, created_at, resolved_at, closed_at) "
                "VALUES (1, 'Billing delay', 'Slow requests', 'SEV2', 'investigating', 1, 'Admin Example', 1, :now, NULL, NULL)"
            ),
            {"now": now},
        )
        connection.execute(
            text(
                "INSERT INTO incident_events (id, incident_id, author_id, kind, body, old_status, new_status, created_at) "
                "VALUES (1, 1, 1, 'comment', 'Checked logs', NULL, NULL, :now)"
            ),
            {"now": now},
        )
        connection.execute(
            text(
                "INSERT INTO deployments (id, service_id, version, environment, status, deployed_by, deployed_at) "
                "VALUES (1, 1, 'v1', 'production', 'success', 'Admin Example', :now)"
            ),
            {"now": now},
        )
    command.upgrade(config, "head")

    with engine.connect() as connection:
        user = connection.execute(text("SELECT id, full_name FROM users")).one()
        service = connection.execute(text("SELECT id, environment FROM services")).one()
        incident = connection.execute(
            text("SELECT id, service_id, assignee_id FROM incidents")
        ).one()
        event = connection.execute(
            text("SELECT incident_id, author_id, body FROM incident_events")
        ).one()
        deployment = connection.execute(
            text("SELECT service_id, deployed_by_id, status FROM deployments")
        ).one()

    assert UUID(user.id) and user.full_name == "Admin Example"
    assert UUID(service.id) and service.environment == "prod"
    assert UUID(incident.id) and incident.service_id == service.id
    assert incident.assignee_id == user.id
    assert event.incident_id == incident.id and event.author_id == user.id
    assert event.body == "Checked logs"
    assert deployment.service_id == service.id and deployment.deployed_by_id == user.id
    assert deployment.status == "succeeded"
    assert "incident_updates" not in inspect(engine).get_table_names()
    engine.dispose()
