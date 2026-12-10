"""Store hashed owner sessions and bound login attempts."""

import sqlalchemy as sa
from alembic import op

revision = "0014_owner_auth"
down_revision = "0013_inbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "owner_sessions",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("key_version", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_owner_sessions_expires_at", "owner_sessions", ["expires_at"])
    op.create_table(
        "login_windows",
        sa.Column("window_start", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("login_windows")
    op.drop_table("owner_sessions")
