"""Persist the singleton candidate profile."""

import sqlalchemy as sa
from alembic import op

revision = "0002_candidate"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "candidate_profile",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.CheckConstraint("id = 1", name="candidate_profile_singleton"),
        sa.CheckConstraint("revision >= 1", name="candidate_profile_revision_positive"),
    )


def downgrade() -> None:
    op.drop_table("candidate_profile")
