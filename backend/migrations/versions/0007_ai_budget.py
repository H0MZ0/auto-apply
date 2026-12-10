"""Persist free inference budgets, cached results and health."""

import sqlalchemy as sa
from alembic import op

revision = "0007_ai_budget"
down_revision = "0006_scheduler"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_usage",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("provider", sa.String(30), primary_key=True),
        sa.Column("requests", sa.Integer(), nullable=False),
    )
    op.create_table(
        "ai_cache",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("response", sa.JSON(), nullable=False),
    )
    op.create_table(
        "ai_health",
        sa.Column("provider", sa.String(30), primary_key=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retry_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    for name in ("ai_health", "ai_cache", "ai_usage"):
        op.drop_table(name)
