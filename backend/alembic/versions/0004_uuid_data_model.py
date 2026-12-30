"""Move core records to UUID keys and user foreign keys."""

from datetime import datetime, timezone
from uuid import uuid4

from alembic import op
import sqlalchemy as sa


revision = "0004_uuid_data_model"
down_revision = "0003_core_api"
branch_labels = None
depends_on = None


def _now():
    return datetime.now(timezone.utc)


def _datetime(value):
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def upgrade():
    bind = op.get_bind()
    metadata = sa.MetaData()
    uuid_type = sa.Uuid(as_uuid=True)

    users = op.create_table(
        "users_v4",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("email", name="uq_users_email_v4"),
        schema=None,
    )
    services = op.create_table(
        "services_v4",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("owner", sa.String(120), nullable=False),
        sa.Column("environment", sa.String(40), nullable=False),
        sa.Column("repo_url", sa.String(500), nullable=True),
        sa.Column("health_status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("name", "environment", name="uq_services_name_environment"),
    )
    incidents = op.create_table(
        "incidents_v4",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(10), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("service_id", uuid_type, sa.ForeignKey("services_v4.id"), nullable=False),
        sa.Column("assignee_id", uuid_type, sa.ForeignKey("users_v4.id"), nullable=True),
        sa.Column("assignee_label", sa.String(120), nullable=True),
        sa.Column("created_by", uuid_type, sa.ForeignKey("users_v4.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    )
    events = op.create_table(
        "incident_events_v4",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("incident_id", uuid_type, sa.ForeignKey("incidents_v4.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", uuid_type, sa.ForeignKey("users_v4.id"), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("old_status", sa.String(30), nullable=True),
        sa.Column("new_status", sa.String(30), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    deployments = op.create_table(
        "deployments_v4",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("service_id", uuid_type, sa.ForeignKey("services_v4.id"), nullable=False),
        sa.Column("version", sa.String(120), nullable=False),
        sa.Column("environment", sa.String(40), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("deployed_by_id", uuid_type, sa.ForeignKey("users_v4.id"), nullable=True),
        sa.Column("deployed_by_label", sa.String(120), nullable=False),
        sa.Column("deployed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    user_rows = bind.execute(sa.text("SELECT id, email, name, password_hash, role, is_active FROM users")).mappings().all()
    user_ids = {row["id"]: uuid4() for row in user_rows}
    user_names = {row["name"].casefold(): user_ids[row["id"]] for row in user_rows}
    user_emails = {row["email"].casefold(): user_ids[row["id"]] for row in user_rows}
    now = _now()
    if user_rows:
        bind.execute(users.insert(), [
            {"id": user_ids[r["id"]], "email": r["email"], "full_name": r["name"], "password_hash": r["password_hash"], "role": r["role"], "is_active": bool(r["is_active"]), "created_at": now, "updated_at": now}
            for r in user_rows
        ])

    service_rows = bind.execute(sa.text("SELECT id, name, owner, environment, repo_url, health_status, created_at, updated_at FROM services")).mappings().all()
    service_ids = {row["id"]: uuid4() for row in service_rows}
    if service_rows:
        bind.execute(services.insert(), [
            {"id": service_ids[r["id"]], "name": r["name"], "owner": r["owner"], "environment": "prod" if r["environment"] == "production" else r["environment"], "repo_url": r["repo_url"], "health_status": r["health_status"], "created_at": _datetime(r["created_at"]) or now, "updated_at": _datetime(r["updated_at"]) or now}
            for r in service_rows
        ])

    incident_rows = bind.execute(sa.text("SELECT id, title, description, severity, status, service_id, assignee, created_by, created_at, resolved_at, closed_at FROM incidents")).mappings().all()
    incident_ids = {row["id"]: uuid4() for row in incident_rows}
    if incident_rows:
        bind.execute(incidents.insert(), [
            {"id": incident_ids[r["id"]], "title": r["title"], "description": r["description"], "severity": r["severity"], "status": r["status"], "service_id": service_ids[r["service_id"]], "assignee_id": user_names.get((r["assignee"] or "").casefold()), "assignee_label": r["assignee"], "created_by": user_ids[r["created_by"]], "created_at": _datetime(r["created_at"]) or now, "updated_at": _datetime(r["created_at"]) or now, "resolved_at": _datetime(r["resolved_at"]), "closed_at": _datetime(r["closed_at"])}
            for r in incident_rows
        ])

    event_rows = bind.execute(sa.text("SELECT id, incident_id, author_id, kind, body, old_status, new_status, created_at FROM incident_events")).mappings().all()
    if event_rows:
        bind.execute(events.insert(), [
            {"id": uuid4(), "incident_id": incident_ids[r["incident_id"]], "author_id": user_ids[r["author_id"]], "kind": r["kind"], "body": r["body"], "old_status": r["old_status"], "new_status": r["new_status"], "created_at": _datetime(r["created_at"]) or now}
            for r in event_rows
        ])

    deployment_rows = bind.execute(sa.text("SELECT id, service_id, version, environment, status, deployed_by, deployed_at FROM deployments")).mappings().all()
    if deployment_rows:
        bind.execute(deployments.insert(), [
            {"id": uuid4(), "service_id": service_ids[r["service_id"]], "version": r["version"], "environment": "prod" if r["environment"] == "production" else r["environment"], "status": {"success": "succeeded", "in_progress": "pending"}.get(r["status"], r["status"]), "deployed_by_id": user_names.get((r["deployed_by"] or "").casefold()) or user_emails.get((r["deployed_by"] or "").casefold()), "deployed_by_label": r["deployed_by"], "deployed_at": _datetime(r["deployed_at"]) or now, "created_at": _datetime(r["deployed_at"]) or now, "updated_at": _datetime(r["deployed_at"]) or now}
            for r in deployment_rows
        ])

    for table in ("incident_updates", "incident_events", "deployments", "incidents", "services", "users"):
        op.drop_table(table)
    for table in ("users_v4", "services_v4", "incidents_v4", "incident_events_v4", "deployments_v4"):
        op.rename_table(table, table.removesuffix("_v4"))

    op.create_index("ix_users_email", "users", ["email"], unique=False)
    op.create_index("ix_incidents_status_severity_service", "incidents", ["status", "severity", "service_id"])
    op.create_index("ix_deployments_service_deployed", "deployments", ["service_id", "deployed_at"])


def downgrade():
    raise NotImplementedError("UUID key migration is intentionally irreversible without restoring a pre-migration backup.")
