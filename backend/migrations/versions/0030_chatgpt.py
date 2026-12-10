"""Persist the local ChatGPT installation, grants and explicit usage permissions."""

import sqlalchemy as sa
from alembic import op

revision = "0030_chatgpt"
down_revision = "0029_cache_retention"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "chatgpt_accounts",
        sa.Column("client_id", sa.String(), primary_key=True),
        sa.Column("subject", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("grant", sa.LargeBinary()),
        sa.Column("models", sa.JSON(), nullable=False),
        sa.Column("selected", sa.String(), nullable=False),
    )
    op.create_table(
        "chatgpt_installation",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("host", sa.String(), nullable=False),
        sa.Column("active", sa.String(), sa.ForeignKey("chatgpt_accounts.client_id")),
        sa.Column("pending", sa.LargeBinary()),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("scheduled", sa.Boolean(), nullable=False),
        sa.CheckConstraint("id = 1", name="chatgpt_singleton"),
    )


def downgrade():
    op.drop_table("chatgpt_installation")
    op.drop_table("chatgpt_accounts")
