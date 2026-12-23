"""Production campaign email review columns on campaign_leads.

Revision ID: 022_campaign_email_review
Revises: 021_atomic_quotas
Create Date: 2026-12-20 12:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "022_campaign_email_review"
down_revision = "021_atomic_quotas"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    if "campaign_leads" in inspector.get_table_names():
        cols = {col["name"] for col in inspector.get_columns("campaign_leads")}
        if "review_subject" not in cols:
            op.add_column("campaign_leads", sa.Column("review_subject", sa.String(), nullable=True))
        if "review_body" not in cols:
            op.add_column("campaign_leads", sa.Column("review_body", sa.String(), nullable=True))
        if "review_reasons" not in cols:
            op.add_column(
                "campaign_leads",
                sa.Column("review_reasons", sa.JSON(), nullable=True),
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    if "campaign_leads" in inspector.get_table_names():
        cols = {col["name"] for col in inspector.get_columns("campaign_leads")}
        if "review_reasons" in cols:
            op.drop_column("campaign_leads", "review_reasons")
        if "review_body" in cols:
            op.drop_column("campaign_leads", "review_body")
        if "review_subject" in cols:
            op.drop_column("campaign_leads", "review_subject")
