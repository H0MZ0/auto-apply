"""Track the scheduler worker heartbeat."""

import sqlalchemy as sa
from alembic import op

revision = "0016_heartbeat"
down_revision = "0015_operations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "worker_heartbeats",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("worker_heartbeats")
