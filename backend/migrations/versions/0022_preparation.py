"""Persist preparation outcomes, delivery scheduling and employer daily reservations."""

import sqlalchemy as sa
from alembic import op

revision = "0022_preparation"
down_revision = "0021_source_health"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "application_control",
        sa.Column("preparation_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    for name, typ, default in [
        ("manual_only", sa.Boolean(), sa.false()),
        ("prepared_by_worker", sa.Boolean(), sa.false()),
        ("package_key", sa.String(64), None),
        ("destination_quote", sa.Text(), None),
        ("queue_reason", sa.Text(), None),
        ("next_attempt_at", sa.DateTime(timezone=True), None),
        ("queue_attempts", sa.Integer(), "0"),
    ]:
        op.add_column(
            "applications", sa.Column(name, typ, nullable=default is None, server_default=default)
        )
    op.create_table(
        "preparation_results",
        sa.Column("posting_id", sa.Integer(), sa.ForeignKey("postings.id"), primary_key=True),
        sa.Column("material_version", sa.Integer(), nullable=False),
        sa.Column("profile_revision", sa.Integer(), nullable=False),
        sa.Column("review_stamp", sa.DateTime(timezone=True)),
        sa.Column("domain", sa.String(253)),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id")),
    )
    op.create_table(
        "company_dispatch_usage",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("company", sa.String(300), primary_key=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )
    op.create_index("ix_applications_queue", "applications", ["status", "next_attempt_at", "id"])


def downgrade():
    raise RuntimeError(
        "Keep preparation and dispatch history when rolling back application images."
    )
