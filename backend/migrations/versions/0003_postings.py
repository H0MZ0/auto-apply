"""Store normalized postings and source identities."""

import sqlalchemy as sa
from alembic import op

revision = "0003_postings"
down_revision = "0002_candidate"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "postings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_kind", sa.String(24), nullable=False),
        sa.Column("source_key", sa.String(100), nullable=False),
        sa.Column("external_id", sa.String(250), nullable=False),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "source_kind", "source_key", "external_id", name="posting_source_identity"
        ),
    )


def downgrade() -> None:
    op.drop_table("postings")
