"""Persist grounded model proposals and their observation/profile revisions."""

import sqlalchemy as sa
from alembic import op

revision = "0023_listing_analysis"
down_revision = "0022_preparation"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "listing_analyses",
        sa.Column("posting_id", sa.Integer(), sa.ForeignKey("postings.id"), primary_key=True),
        sa.Column("source_revision", sa.String(64), nullable=False),
        sa.Column("profile_revision", sa.Integer(), nullable=False),
        sa.Column("material_version", sa.Integer(), nullable=False),
        sa.Column("context_key", sa.String(64), nullable=False),
        sa.Column("response", sa.JSON()),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("listing_analyses")
