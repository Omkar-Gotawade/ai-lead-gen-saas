"""Persist campaign-step send identity separately from provider Message-ID.

Revision ID: 015_campaign_step_idempotency
Revises: cbe53f97b98e
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "015_campaign_step_idempotency"
down_revision = "cbe53f97b98e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sending_logs",
        sa.Column("campaign_lead_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "sending_logs",
        sa.Column("provider_message_id", sa.String(), nullable=True),
    )
    op.create_foreign_key(
        "fk_sending_logs_campaign_lead_id",
        "sending_logs",
        "campaign_leads",
        ["campaign_lead_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint(
        "uq_sending_logs_campaign_lead_step",
        "sending_logs",
        ["campaign_lead_id", "step_index"],
    )
    op.execute(
        """
        UPDATE sending_logs
        SET provider_message_id = message_id
        WHERE campaign_id IS NOT NULL
          AND step_index = 1
          AND message_id IS NOT NULL
        """
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_sending_logs_campaign_lead_step",
        "sending_logs",
        type_="unique",
    )
    op.drop_constraint(
        "fk_sending_logs_campaign_lead_id",
        "sending_logs",
        type_="foreignkey",
    )
    op.drop_column("sending_logs", "provider_message_id")
    op.drop_column("sending_logs", "campaign_lead_id")
