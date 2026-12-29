"""Initial OpsPilot schema."""
from alembic import op
import sqlalchemy as sa
revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None
def upgrade():
    op.create_table("users",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("email",sa.String(255),nullable=False,unique=True),sa.Column("name",sa.String(120),nullable=False),sa.Column("password_hash",sa.String(255),nullable=False),sa.Column("role",sa.String(20),nullable=False))
    op.create_index("ix_users_email","users",["email"])
    op.create_table("services",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("name",sa.String(120),nullable=False,unique=True),sa.Column("owner",sa.String(120),nullable=False),sa.Column("environment",sa.String(40),nullable=False),sa.Column("repo_url",sa.String(500)),sa.Column("health_status",sa.String(20),nullable=False),sa.Column("created_at",sa.DateTime(timezone=True),nullable=False))
    op.create_table("incidents",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("title",sa.String(200),nullable=False),sa.Column("description",sa.Text(),nullable=False),sa.Column("severity",sa.String(10),nullable=False),sa.Column("status",sa.String(30),nullable=False),sa.Column("service_id",sa.Integer(),sa.ForeignKey("services.id"),nullable=False),sa.Column("assignee",sa.String(120)),sa.Column("created_by",sa.Integer(),sa.ForeignKey("users.id"),nullable=False),sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),sa.Column("resolved_at",sa.DateTime(timezone=True)))
    op.create_table("incident_updates",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("incident_id",sa.Integer(),sa.ForeignKey("incidents.id"),nullable=False),sa.Column("user_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=False),sa.Column("message",sa.Text(),nullable=False),sa.Column("created_at",sa.DateTime(timezone=True),nullable=False))
    op.create_table("deployments",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("service_id",sa.Integer(),sa.ForeignKey("services.id"),nullable=False),sa.Column("version",sa.String(120),nullable=False),sa.Column("environment",sa.String(40),nullable=False),sa.Column("status",sa.String(30),nullable=False),sa.Column("deployed_by",sa.String(120),nullable=False),sa.Column("deployed_at",sa.DateTime(timezone=True),nullable=False))
def downgrade():
    for table in ["deployments","incident_updates","incidents","services","users"]: op.drop_table(table)
