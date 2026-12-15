"""Persist provider-confirmed delivery and bounce timestamps.

Revision ID: 017_email_delivery_metrics
Revises: 016_campaign_email_lifecycle
"""
from alembic import op
import sqlalchemy as sa


revision = "017_email_delivery_metrics"
down_revision = "016_campaign_email_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sending_logs",
        sa.Column("delivered_at", sa.DateTime(), nullable=True),
    )
    op.add_column(
        "sending_logs",
        sa.Column("bounced_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_sending_logs_user_delivered_at",
        "sending_logs",
        ["user_id", "delivered_at"],
    )
    op.create_index(
        "ix_sending_logs_user_bounced_at",
        "sending_logs",
        ["user_id", "bounced_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_sending_logs_user_bounced_at", table_name="sending_logs")
    op.drop_index("ix_sending_logs_user_delivered_at", table_name="sending_logs")
    op.drop_column("sending_logs", "bounced_at")
    op.drop_column("sending_logs", "delivered_at")
