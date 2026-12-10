"""Persist versioned candidate documents in the private database."""

import sqlalchemy as sa
from alembic import op

revision = "0009_documents"
down_revision = "0008_posting_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("posting_id", sa.Integer(), sa.ForeignKey("postings.id", ondelete="SET NULL")),
        sa.Column("profile_revision", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("language", sa.String(2), nullable=False),
        sa.Column("content_type", sa.String(80), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_documents_posting_id", "documents", ["posting_id"])


def downgrade() -> None:
    op.drop_index("ix_documents_posting_id", table_name="documents")
    op.drop_table("documents")
