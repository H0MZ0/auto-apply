"""Add application identity, state and history."""

import sqlalchemy as sa
from alembic import op

revision = "0010_applications"
down_revision = "0009_documents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "applications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "posting_id",
            sa.Integer(),
            sa.ForeignKey("postings.id", ondelete="SET NULL"),
            unique=True,
        ),
        sa.Column("url_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("url", sa.String(2100), nullable=False),
        sa.Column("company", sa.String(300), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("cv_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="RESTRICT")),
        sa.Column("email_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="RESTRICT")),
        sa.Column("recipient", sa.String(254)),
        sa.Column("recipient_evidence", sa.String(2100)),
        sa.Column("gmail_message_id", sa.String(200), unique=True),
        sa.Column("gmail_thread_id", sa.String(200)),
        sa.CheckConstraint(
            "status IN ('draft','pending_review','approved','dry_run','sending','submitted',"
            "'uncertain','replied','interview','offer','rejected','withdrawn')",
            name="application_status_known",
        ),
    )
    op.create_index("ix_applications_status", "applications", ["status"])
    op.create_index("ix_applications_gmail_thread_id", "applications", ["gmail_thread_id"])
    op.create_table(
        "application_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "application_id",
            sa.Integer(),
            sa.ForeignKey("applications.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("actor", sa.String(30), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_application_events_application_id", "application_events", ["application_id"]
    )


def downgrade() -> None:
    op.drop_table("application_events")
    op.drop_table("applications")
