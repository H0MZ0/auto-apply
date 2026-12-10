"""Record scan yield and owner-approved employer identity."""

import sqlalchemy as sa
from alembic import op

revision = "0021_source_health"
down_revision = "0020_evidence_versions"
branch_labels = None
depends_on = None


def upgrade():
    for field in ("official_domain", "last_error"):
        op.add_column("company_sources", sa.Column(field, sa.String(300)))
    op.add_column("company_sources", sa.Column("last_success_at", sa.DateTime(timezone=True)))
    for field in ("failure_streak", "observed_count", "intern_count", "qualified_count"):
        op.add_column(
            "company_sources", sa.Column(field, sa.Integer(), nullable=False, server_default="0")
        )


def downgrade():
    for field in (
        "official_domain",
        "last_error",
        "last_success_at",
        "failure_streak",
        "observed_count",
        "intern_count",
        "qualified_count",
    ):
        op.drop_column("company_sources", field)
