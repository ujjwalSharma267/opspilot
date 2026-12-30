"""Add active state to users."""

from alembic import op
import sqlalchemy as sa


revision = "0002_user_is_active"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade():
    op.drop_column("users", "is_active")
