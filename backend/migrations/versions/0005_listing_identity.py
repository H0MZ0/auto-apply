"""Keep canonical posting identities and availability."""

from hashlib import sha256

import sqlalchemy as sa
from alembic import op

from app.discovery.eligibility import canonical_url

revision = "0005_listing_identity"
down_revision = "0004_company_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("postings", sa.Column("canonical_url", sa.String(2100), nullable=True))
    op.add_column("postings", sa.Column("url_hash", sa.String(64), nullable=True))
    op.add_column(
        "postings", sa.Column("active", sa.Boolean(), server_default=sa.true(), nullable=False)
    )
    if op.get_context().as_sql:
        op.execute("""
            UPDATE postings SET canonical_url = document->>'url',
                url_hash = encode(sha256(convert_to(document->>'url', 'UTF8')), 'hex')
        """)
    else:
        connection = op.get_bind()
        postings = sa.table(
            "postings",
            sa.column("id"),
            sa.column("document", sa.JSON()),
            sa.column("canonical_url"),
            sa.column("url_hash"),
        )
        for record in connection.execute(sa.select(postings.c.id, postings.c.document)):
            url = canonical_url(record.document["url"])
            connection.execute(
                postings.update()
                .where(postings.c.id == record.id)
                .values(canonical_url=url, url_hash=sha256(url.encode()).hexdigest())
            )
    op.alter_column("postings", "canonical_url", nullable=False)
    op.alter_column("postings", "url_hash", nullable=False)
    op.alter_column("postings", "active", server_default=None)
    op.create_index("ix_postings_url_hash", "postings", ["url_hash"])


def downgrade() -> None:
    op.drop_index("ix_postings_url_hash", table_name="postings")
    for name in ("active", "url_hash", "canonical_url"):
        op.drop_column("postings", name)
