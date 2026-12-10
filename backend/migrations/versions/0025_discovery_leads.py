"""Store durable review items and per-feed cursors."""

import sqlalchemy as sa
from alembic import op

revision = "0025_discovery_leads"
down_revision = "0024_vacancy_identity"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "discovery_leads",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("origin", sa.String(300), nullable=False),
        sa.Column("url", sa.String(2100), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("closed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "feed_cursors",
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("cursor", sa.Text(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("discovery_leads")
    op.drop_table("feed_cursors")
