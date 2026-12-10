"""Date cache entries so the worker can prune them in bounded batches."""

import sqlalchemy as sa
from alembic import op

revision = "0029_cache_retention"
down_revision = "0028_job_metrics"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "ai_cache",
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_ai_cache_created_at", "ai_cache", ["created_at"])


def downgrade():
    op.drop_index("ix_ai_cache_created_at", table_name="ai_cache")
    op.drop_column("ai_cache", "created_at")
