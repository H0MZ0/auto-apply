"""Measure the most recent job invocation without retaining unbounded samples."""

import sqlalchemy as sa
from alembic import op

revision = "0028_job_metrics"
down_revision = "0027_followup_evidence"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("job_health", sa.Column("started_at", sa.DateTime(timezone=True)))
    op.add_column("job_health", sa.Column("metrics", sa.JSON()))
    op.alter_column(
        "job_health", "finished_at", existing_type=sa.DateTime(timezone=True), nullable=True
    )


def downgrade():
    raise RuntimeError("Keep job history during image rollback.")
