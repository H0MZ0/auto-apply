"""Index the shortlist of plausible internship candidates."""

import sqlalchemy as sa
from alembic import op

revision = "0018_discovery_search"
down_revision = "0017_followups"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "postings",
        sa.Column("internship_candidate", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.execute("""
        UPDATE postings SET internship_candidate = (
            lower(document->>'title') ~ '\\m(intern(s|ship|ships)?|stage|stagiaire|pfe|trainee|co[- ]op)\\M'
            OR coalesce(lower(document->'evidence'->>'employment_type') IN ('intern', 'internship'), false)
        )
    """)
    op.alter_column("postings", "internship_candidate", server_default=None)
    op.create_index(
        "ix_postings_active_candidate", "postings", ["active", "internship_candidate", "id"]
    )


def downgrade() -> None:
    op.drop_index("ix_postings_active_candidate", table_name="postings")
    op.drop_column("postings", "internship_candidate")
