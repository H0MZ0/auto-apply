"""Preserve owner evidence across repeated discovery scans."""

import sqlalchemy as sa
from alembic import op

revision = "0008_posting_review"
down_revision = "0007_ai_budget"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "posting_reviews",
        sa.Column("url_hash", sa.String(64), primary_key=True),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.Column(
            "verified_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_table("posting_reviews")
