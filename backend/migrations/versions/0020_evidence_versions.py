"""Keep observation history and bind verification, materials and approvals to their input."""

import sqlalchemy as sa
from alembic import op

revision = "0020_evidence_versions"
down_revision = "0019_ai_claims"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("postings", sa.Column("material_hash", sa.String(64)))
    op.add_column(
        "postings", sa.Column("material_version", sa.Integer(), nullable=False, server_default="1")
    )
    op.add_column("posting_reviews", sa.Column("source_revision", sa.String(64)))
    op.add_column("documents", sa.Column("source_revision", sa.String(64)))
    op.add_column("applications", sa.Column("approved_package", sa.String(64)))
    op.create_table(
        "posting_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("posting_id", sa.Integer(), sa.ForeignKey("postings.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("posting_id", "version", name="historical_posting_version"),
    )
    op.create_table(
        "verification_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("url_hash", sa.String(64), nullable=False),
        sa.Column("source_revision", sa.String(64)),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.execute("""CREATE FUNCTION archive_posting_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.material_hash IS DISTINCT FROM NEW.material_hash OR OLD.active IS DISTINCT FROM NEW.active THEN
            INSERT INTO posting_history(posting_id, version, document, last_seen_at)
              VALUES (OLD.id, OLD.material_version, OLD.document, OLD.last_seen_at);
            NEW.material_version := OLD.material_version + 1;
          END IF;
          RETURN NEW;
        END $$""")
    op.execute("""CREATE TRIGGER archive_posting BEFORE UPDATE ON postings
                  FOR EACH ROW EXECUTE FUNCTION archive_posting_change()""")
    op.execute("""CREATE FUNCTION archive_verification_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          INSERT INTO verification_history(url_hash, source_revision, document, verified_at)
            VALUES (OLD.url_hash, OLD.source_revision, OLD.document, OLD.verified_at);
          RETURN NEW;
        END $$""")
    op.execute("""CREATE TRIGGER archive_verification BEFORE UPDATE ON posting_reviews
                  FOR EACH ROW EXECUTE FUNCTION archive_verification_change()""")


def downgrade():
    raise RuntimeError(
        "Evidence history must be retained. Roll back the application with the additive schema in place."
    )
