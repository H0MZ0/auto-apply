"""Retain one independently reserved follow-up attempt and verified provider evidence."""

import sqlalchemy as sa
from alembic import op

revision = "0027_followup_evidence"
down_revision = "0026_job_health"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("followups", sa.Column("attempted_at", sa.DateTime(timezone=True)))
    op.add_column("followups", sa.Column("provider_id", sa.String(200)))


def downgrade():
    raise RuntimeError("Retain follow-up delivery evidence during image rollback.")
