"""Persist owner-configured company boards."""

import sqlalchemy as sa
from alembic import op

revision = "0004_company_sources"
down_revision = "0003_postings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "company_sources",
        sa.Column("kind", sa.String(24), primary_key=True),
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("company", sa.String(300), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("company_sources")
