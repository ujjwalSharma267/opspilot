"""Add incident event history and core timestamps and indexes."""

from alembic import op
import sqlalchemy as sa


revision = "0003_core_api"
down_revision = "0002_user_is_active"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "services",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.add_column(
        "incidents", sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_table(
        "incident_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "incident_id",
            sa.Integer(),
            sa.ForeignKey("incidents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("old_status", sa.String(30), nullable=True),
        sa.Column("new_status", sa.String(30), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index("ix_incident_events_incident_id", "incident_events", ["incident_id"])
    op.create_index("ix_incidents_status_severity_service", "incidents", ["status", "severity", "service_id"])
    op.create_index("ix_deployments_service_deployed", "deployments", ["service_id", "deployed_at"])
    op.execute(sa.text("UPDATE services SET environment = 'prod' WHERE environment = 'production'"))
    op.execute(sa.text("UPDATE deployments SET environment = 'prod' WHERE environment = 'production'"))

    op.execute(
        sa.text(
            "INSERT INTO incident_events (incident_id, author_id, kind, body, created_at) "
            "SELECT incident_id, user_id, 'comment', message, created_at FROM incident_updates"
        )
    )


def downgrade():
    op.drop_index("ix_deployments_service_deployed", table_name="deployments")
    op.drop_index("ix_incidents_status_severity_service", table_name="incidents")
    op.drop_index("ix_incident_events_incident_id", table_name="incident_events")
    op.drop_table("incident_events")
    with op.batch_alter_table("incidents") as batch_op:
        batch_op.drop_column("closed_at")
    with op.batch_alter_table("services") as batch_op:
        batch_op.drop_column("updated_at")
