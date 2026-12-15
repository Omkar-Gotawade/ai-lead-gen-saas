"""Add authoritative unsubscribe and provider-scoped webhook correlation.

Revision ID: 016_campaign_email_lifecycle
Revises: 015_campaign_step_idempotency
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "016_campaign_email_lifecycle"
down_revision = "015_campaign_step_idempotency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("leads", sa.Column("unsubscribed_at", sa.DateTime(), nullable=True))
    op.add_column(
        "email_provider_settings",
        sa.Column("sendgrid_webhook_public_key", sa.String(), nullable=True),
    )
    op.add_column(
        "sending_logs",
        sa.Column(
            "provider_settings_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.add_column(
        "sending_logs",
        sa.Column("provider_request_id", sa.String(), nullable=True),
    )
    op.add_column(
        "sending_logs",
        sa.Column("provider_event_message_id", sa.String(), nullable=True),
    )
    op.create_foreign_key(
        "fk_sending_logs_provider_settings_id",
        "sending_logs",
        "email_provider_settings",
        ["provider_settings_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "inbound_events",
        sa.Column(
            "provider_settings_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.add_column(
        "inbound_events",
        sa.Column("provider_event_id", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "inbound_events",
        sa.Column("parsed_sendgrid_message_id", sa.String(length=255), nullable=True),
    )
    op.create_foreign_key(
        "fk_inbound_events_provider_settings_id",
        "inbound_events",
        "email_provider_settings",
        ["provider_settings_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint(
        "uq_inbound_events_provider_event",
        "inbound_events",
        ["provider_settings_id", "provider_event_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_inbound_events_provider_event",
        "inbound_events",
        type_="unique",
    )
    op.drop_constraint(
        "fk_inbound_events_provider_settings_id",
        "inbound_events",
        type_="foreignkey",
    )
    op.drop_column("inbound_events", "parsed_sendgrid_message_id")
    op.drop_column("inbound_events", "provider_event_id")
    op.drop_column("inbound_events", "provider_settings_id")
    op.drop_constraint(
        "fk_sending_logs_provider_settings_id",
        "sending_logs",
        type_="foreignkey",
    )
    op.drop_column("sending_logs", "provider_event_message_id")
    op.drop_column("sending_logs", "provider_request_id")
    op.drop_column("sending_logs", "provider_settings_id")
    op.drop_column("email_provider_settings", "sendgrid_webhook_public_key")
    op.drop_column("leads", "unsubscribed_at")
