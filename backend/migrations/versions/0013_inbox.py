"""Persist Gmail replies and imported alert identities."""

import sqlalchemy as sa
from alembic import op

revision = "0013_inbox"
down_revision = "0012_dispatch"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("applications", sa.Column("last_inbox_sync_at", sa.DateTime(timezone=True)))
    op.create_table(
        "inbox_messages",
        sa.Column("gmail_id", sa.String(200), primary_key=True),
        sa.Column(
            "application_id",
            sa.Integer(),
            sa.ForeignKey("applications.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("sender", sa.String(500), nullable=False),
        sa.Column("subject", sa.String(500), nullable=False),
        sa.Column("snippet", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_inbox_messages_application_id", "inbox_messages", ["application_id"])
    op.create_index("ix_inbox_messages_received_at", "inbox_messages", ["received_at"])
    op.create_table(
        "gmail_alert_imports",
        sa.Column("gmail_id", sa.String(200), primary_key=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("gmail_alert_imports")
    op.drop_table("inbox_messages")
    op.drop_column("applications", "last_inbox_sync_at")
