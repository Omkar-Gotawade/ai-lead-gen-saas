"""Add atomic resource quota columns, discovery reservation fields, and C2 status/delivery tracking.

Revision ID: 021_atomic_quotas
Revises: 020_early_access_and_quotas
Create Date: 2026-12-13 19:15:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "021_atomic_quotas"
down_revision = "020_early_access_and_quotas"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    org_quota_cols = {col["name"] for col in inspector.get_columns("org_quotas")}
    if "max_active_campaigns" not in org_quota_cols:
        op.add_column(
            "org_quotas",
            sa.Column("max_active_campaigns", sa.Integer(), nullable=False, server_default="2"),
        )
    if "max_stored_leads" not in org_quota_cols:
        op.add_column(
            "org_quotas",
            sa.Column("max_stored_leads", sa.Integer(), nullable=False, server_default="500"),
        )
    if "max_sequence_steps" not in org_quota_cols:
        op.add_column(
            "org_quotas",
            sa.Column("max_sequence_steps", sa.Integer(), nullable=False, server_default="4"),
        )
    if "monthly_discovery_limit" not in org_quota_cols:
        op.add_column(
            "org_quotas",
            sa.Column("monthly_discovery_limit", sa.Integer(), nullable=False, server_default="200"),
        )
    if "discovery_used_this_month" not in org_quota_cols:
        op.add_column(
            "org_quotas",
            sa.Column("discovery_used_this_month", sa.Integer(), nullable=False, server_default="0"),
        )
    if "discovery_reserved_this_month" not in org_quota_cols:
        op.add_column(
            "org_quotas",
            sa.Column("discovery_reserved_this_month", sa.Integer(), nullable=False, server_default="0"),
        )
    if "discovery_period_start" not in org_quota_cols:
        op.add_column(
            "org_quotas",
            sa.Column(
                "discovery_period_start",
                sa.Date(),
                nullable=False,
                server_default=sa.text("date_trunc('month', now() AT TIME ZONE 'UTC')::date"),
            ),
        )
    if "daily_ai_generation_limit" not in org_quota_cols:
        op.add_column(
            "org_quotas",
            sa.Column("daily_ai_generation_limit", sa.Integer(), nullable=False, server_default="50"),
        )
    if "ai_generations_today" not in org_quota_cols:
        op.add_column(
            "org_quotas",
            sa.Column("ai_generations_today", sa.Integer(), nullable=False, server_default="0"),
        )
    if "ai_reserved_today" not in org_quota_cols:
        op.add_column(
            "org_quotas",
            sa.Column("ai_reserved_today", sa.Integer(), nullable=False, server_default="0"),
        )
    if "ai_period_start" not in org_quota_cols:
        op.add_column(
            "org_quotas",
            sa.Column(
                "ai_period_start",
                sa.Date(),
                nullable=False,
                server_default=sa.text("(now() AT TIME ZONE 'UTC')::date"),
            ),
        )

    existing_checks = {ck["name"] for ck in inspector.get_check_constraints("org_quotas")}
    if "ck_org_quotas_non_negative_counters" not in existing_checks:
        op.create_check_constraint(
            "ck_org_quotas_non_negative_counters",
            "org_quotas",
            "emails_sent_this_period >= 0 AND discovery_used_this_month >= 0 "
            "AND discovery_reserved_this_month >= 0 AND ai_generations_today >= 0 "
            "AND ai_reserved_today >= 0",
        )
    if "ck_org_quotas_non_negative_limits" not in existing_checks:
        op.create_check_constraint(
            "ck_org_quotas_non_negative_limits",
            "org_quotas",
            "email_limit_per_period >= 0 AND max_active_campaigns >= 0 "
            "AND max_stored_leads >= 0 AND monthly_discovery_limit >= 0 "
            "AND max_sequence_steps >= 0 AND daily_ai_generation_limit >= 0",
        )

    job_cols = {col["name"] for col in inspector.get_columns("lead_discovery_jobs")}
    if "quota_reserved" not in job_cols:
        op.add_column(
            "lead_discovery_jobs",
            sa.Column("quota_reserved", sa.Integer(), nullable=False, server_default="0"),
        )
    if "quota_settled" not in job_cols:
        op.add_column(
            "lead_discovery_jobs",
            sa.Column("quota_settled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        )

    ea_cols = {col["name"] for col in inspector.get_columns("early_access_applications")}
    if "invite_delivery_status" not in ea_cols:
        op.add_column(
            "early_access_applications",
            sa.Column("invite_delivery_status", sa.String(length=32), nullable=True),
        )
    if "status_token_hash" not in ea_cols:
        op.add_column(
            "early_access_applications",
            sa.Column("status_token_hash", sa.String(length=128), nullable=True),
        )
        op.create_unique_constraint(
            "uq_early_access_status_token_hash",
            "early_access_applications",
            ["status_token_hash"],
        )

    cl_cols = {col["name"] for col in inspector.get_columns("campaign_leads")}
    if "last_sent_at" not in cl_cols:
        op.add_column(
            "campaign_leads",
            sa.Column("last_sent_at", sa.DateTime(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()

    has_quota_usage = bind.execute(
        sa.text(
            "SELECT 1 FROM org_quotas WHERE "
            "discovery_used_this_month > 0 OR discovery_reserved_this_month > 0 "
            "OR ai_generations_today > 0 OR ai_reserved_today > 0 "
            "OR max_active_campaigns <> 2 OR max_stored_leads <> 500 "
            "OR monthly_discovery_limit <> 200 OR max_sequence_steps <> 4 "
            "OR daily_ai_generation_limit <> 50 LIMIT 1"
        )
    ).first()
    has_job_reservations = bind.execute(
        sa.text("SELECT 1 FROM lead_discovery_jobs WHERE quota_reserved > 0 LIMIT 1")
    ).first()
    has_status_tokens = bind.execute(
        sa.text("SELECT 1 FROM early_access_applications WHERE status_token_hash IS NOT NULL LIMIT 1")
    ).first()

    if has_quota_usage or has_job_reservations or has_status_tokens:
        raise RuntimeError(
            "Refusing destructive downgrade of 021_atomic_quotas while quota usage/overrides or status tokens exist."
        )

    op.drop_constraint("uq_early_access_status_token_hash", "early_access_applications", type_="unique")
    op.drop_column("early_access_applications", "status_token_hash")
    op.drop_column("early_access_applications", "invite_delivery_status")

    op.drop_column("lead_discovery_jobs", "quota_settled")
    op.drop_column("lead_discovery_jobs", "quota_reserved")

    op.drop_constraint("ck_org_quotas_non_negative_limits", "org_quotas", type_="check")
    op.drop_constraint("ck_org_quotas_non_negative_counters", "org_quotas", type_="check")
    op.drop_column("org_quotas", "ai_period_start")
    op.drop_column("org_quotas", "ai_reserved_today")
    op.drop_column("org_quotas", "ai_generations_today")
    op.drop_column("org_quotas", "daily_ai_generation_limit")
    op.drop_column("org_quotas", "discovery_period_start")
    op.drop_column("org_quotas", "discovery_reserved_this_month")
    op.drop_column("org_quotas", "discovery_used_this_month")
    op.drop_column("org_quotas", "monthly_discovery_limit")
    op.drop_column("org_quotas", "max_sequence_steps")
    op.drop_column("org_quotas", "max_stored_leads")
    op.drop_column("org_quotas", "max_active_campaigns")
