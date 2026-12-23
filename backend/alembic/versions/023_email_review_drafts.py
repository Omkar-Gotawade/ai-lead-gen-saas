"""Add email_review_drafts table for AI email human-review enforcement.

Revision ID: 023_email_review_drafts
Revises: 022_campaign_email_review
Create Date: 2026-12-21 03:35:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql


revision = "023_email_review_drafts"
down_revision = "022_campaign_email_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    if "email_review_drafts" not in inspector.get_table_names():
        op.create_table(
            "email_review_drafts",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column(
                "campaign_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("campaigns.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "campaign_lead_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("campaign_leads.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "lead_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("leads.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("step_index", sa.Integer(), nullable=False),
            sa.Column("subject", sa.String(), nullable=False),
            sa.Column("body", sa.String(), nullable=False),
            sa.Column("fallback_used", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column(
                "unsupported_claims",
                postgresql.JSONB(astext_type=sa.Text()),
                nullable=False,
                server_default=sa.text("'[]'::jsonb"),
            ),
            sa.Column("review_required", sa.Boolean(), nullable=False, server_default="true"),
            sa.Column(
                "review_reasons",
                postgresql.JSONB(astext_type=sa.Text()),
                nullable=False,
                server_default=sa.text("'[]'::jsonb"),
            ),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
            sa.Column(
                "reviewed_by",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.Column("in_reply_to", sa.String(), nullable=True),
            sa.Column("references", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
            sa.UniqueConstraint(
                "campaign_lead_id",
                "step_index",
                name="uq_email_review_drafts_campaign_lead_step",
            ),
        )
        op.create_index("ix_email_review_drafts_org_id", "email_review_drafts", ["org_id"])
        op.create_index("ix_email_review_drafts_campaign_id", "email_review_drafts", ["campaign_id"])
        op.create_index("ix_email_review_drafts_campaign_lead_id", "email_review_drafts", ["campaign_lead_id"])
        op.create_index("ix_email_review_drafts_lead_id", "email_review_drafts", ["lead_id"])
        op.create_index("ix_email_review_drafts_status", "email_review_drafts", ["status"])
        op.create_index("ix_email_review_drafts_org_status", "email_review_drafts", ["org_id", "status"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "email_review_drafts" in inspector.get_table_names():
        op.drop_table("email_review_drafts")
