"""Record operational events and Telegram delivery state."""

import sqlalchemy as sa
from alembic import op

revision = "0015_operations"
down_revision = "0014_owner_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "system_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("category", sa.String(50), nullable=False),
        sa.Column("level", sa.String(15), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_system_events_created_at", "system_events", ["created_at"])
    op.create_table(
        "telegram_deliveries",
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("telegram_id", sa.String(100)),
    )
    op.create_index("ix_telegram_deliveries_state", "telegram_deliveries", ["state"])


def downgrade() -> None:
    op.drop_table("telegram_deliveries")
    op.drop_table("system_events")
