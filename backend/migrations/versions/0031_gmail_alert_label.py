"""Store the owner's recruitment alert label."""

import sqlalchemy as sa
from alembic import op

revision = "0031_gmail_alert_label"
down_revision = "0030_chatgpt"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("gmail_connections", sa.Column("alert_label_id", sa.String(100), nullable=True))


def downgrade():
    op.drop_column("gmail_connections", "alert_label_id")
