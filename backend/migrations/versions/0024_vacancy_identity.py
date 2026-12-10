"""Reserve one application per stable ATS identity, preserving legacy duplicates for review."""

import sqlalchemy as sa
from alembic import op

revision = "0024_vacancy_identity"
down_revision = "0023_listing_analysis"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "vacancy_claims",
        sa.Column("identity", sa.String(400), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id"), nullable=False),
    )
    # Backfill old owner/history records in SQL, including in offline migrations. Never remove a duplicate.
    op.execute("""
        WITH candidates AS (
          SELECT a.id, a.url, p.source_kind AS kind, p.source_key AS board, p.external_id AS ext,
          regexp_match(a.url, '^https://(?:[b]oards|job-boards|job-boards[.]eu)[.]greenhouse[.]io/([A-Za-z0-9_.-]+)/jobs/([0-9]+)(?:[/?#]|$)') AS gh,
          regexp_match(a.url, '^https://jobs([.]eu)?[.]lever[.]co/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)(?:/apply)?/?(?:[?#]|$)') AS lever,
          regexp_match(a.url, '^https://jobs[.]ashbyhq[.]com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)(?:/application)?/?(?:[?#]|$)') AS ashby,
          regexp_match(a.url, '^https://jobs[.]smartrecruiters[.]com/([A-Za-z0-9_.-]+)/([0-9]+)(?:[-/?#]|$)') AS sr
          FROM applications a LEFT JOIN postings p ON p.id=a.posting_id
        ), keys AS (
          SELECT id, CASE WHEN gh IS NOT NULL THEN 'greenhouse:' || lower(gh[1]) || ':' || gh[2]
            WHEN lever IS NOT NULL THEN CASE WHEN lever[1] IS NULL THEN 'lever:' ELSE 'lever_eu:' END || lower(lever[2]) || ':' || lever[3]
            WHEN ashby IS NOT NULL THEN 'ashby:' || lower(ashby[1]) || ':' || ashby[2]
            WHEN sr IS NOT NULL THEN 'smartrecruiters:' || lower(sr[1]) || ':' || sr[2]
            WHEN kind IN ('greenhouse','ashby','lever','lever_eu','smartrecruiters','smartrecruiters_ma')
            THEN replace(kind,'smartrecruiters_ma','smartrecruiters') || ':' || lower(board) || ':' || ext END AS identity
          FROM candidates)
        INSERT INTO vacancy_claims(identity,application_id) SELECT identity,min(id) FROM keys WHERE identity IS NOT NULL GROUP BY identity
    """)


def downgrade():
    op.drop_table("vacancy_claims")
