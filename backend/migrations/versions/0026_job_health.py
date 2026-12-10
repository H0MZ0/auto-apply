"""Retain last execution outcome for each scheduler job."""

import sqlalchemy as sa
from alembic import op

revision = "0026_job_health"
down_revision = "0025_discovery_leads"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "job_health",
        sa.Column("name", sa.String(80), primary_key=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table("job_health")
