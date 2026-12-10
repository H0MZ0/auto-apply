"""Prevent concurrent duplicate free inference requests."""

import sqlalchemy as sa
from alembic import op

revision = "0019_ai_claims"
down_revision = "0018_discovery_search"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_claims",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("owner", sa.String(32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ai_claims_expires_at", "ai_claims", ["expires_at"])


def downgrade() -> None:
    op.drop_table("ai_claims")
