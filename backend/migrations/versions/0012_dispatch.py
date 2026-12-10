"""Persist exclusive delivery attempts and automation activation."""

import sqlalchemy as sa
from alembic import op

revision = "0012_dispatch"
down_revision = "0011_gmail_oauth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("applications", sa.Column("send_started_at", sa.DateTime(timezone=True)))
    op.create_table(
        "application_control",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("auto_authorized", sa.Boolean(), nullable=False),
        sa.Column("paused", sa.Boolean(), nullable=False),
    )
    op.execute(
        "INSERT INTO application_control (id, auto_authorized, paused) VALUES (1, false, false)"
    )
    op.create_table(
        "dispatch_usage",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("dispatch_usage")
    op.drop_table("application_control")
    op.drop_column("applications", "send_started_at")
