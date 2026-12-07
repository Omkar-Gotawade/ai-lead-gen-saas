"""Add onboarding, business profile, feedback, and guided campaign tables.

Revision ID: 015_onboarding
Revises: cbe53f97b98e
Create Date: 2026-12-06

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "015_onboarding"
down_revision = "cbe53f97b98e"
branch_labels = None
depends_on = None


def _tables(bind):
    return set(sa.inspect(bind).get_table_names())


def upgrade():
    bind = op.get_bind()
    tables = _tables(bind)
    json_type = postgresql.JSONB(astext_type=sa.Text())

    if "business_profiles" not in tables:
        op.create_table(
            "business_profiles",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("company_name", sa.String(255)),
            sa.Column("website", sa.String(1000)),
            sa.Column("industry", sa.String(255)),
            sa.Column("business_model", sa.String(255)),
            sa.Column("business_description", sa.Text()),
            sa.Column("products_and_services", json_type, nullable=False, server_default="[]"),
            sa.Column("value_proposition", sa.Text()),
            sa.Column("ideal_customer_description", sa.Text()),
            sa.Column("target_industries", json_type, nullable=False, server_default="[]"),
            sa.Column("target_job_titles", json_type, nullable=False, server_default="[]"),
            sa.Column("target_locations", json_type, nullable=False, server_default="[]"),
            sa.Column("target_company_sizes", json_type, nullable=False, server_default="[]"),
            sa.Column("customer_pain_points", json_type, nullable=False, server_default="[]"),
            sa.Column("exclusion_criteria", sa.Text()),
            sa.Column("outreach_goals", json_type, nullable=False, server_default="[]"),
            sa.Column("email_tone", sa.String(50)),
            sa.Column("preferred_language", sa.String(50)),
            sa.Column("call_to_action", sa.String(255)),
            sa.Column("outreach_volume", sa.String(50)),
            sa.Column("role", sa.String(50)),
            sa.Column("completion_status", sa.String(20), nullable=False, server_default="draft"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_business_profiles_user_id", "business_profiles", ["user_id"], unique=True)

    if "user_onboarding_states" not in tables:
        op.create_table(
            "user_onboarding_states",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("status", sa.String(30), nullable=False, server_default="not_started"),
            sa.Column("current_step", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("completed_steps", json_type, nullable=False, server_default="[]"),
            sa.Column("draft", json_type, nullable=False, server_default="{}"),
            sa.Column("origin", sa.String(40), nullable=False, server_default="new"),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("getting_started_dismissed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("getting_started_minimized", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("guidance_dismissed", json_type, nullable=False, server_default="[]"),
            sa.Column("started_at", sa.DateTime()),
            sa.Column("completed_at", sa.DateTime()),
            sa.Column("skipped_at", sa.DateTime()),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_user_onboarding_states_user_id", "user_onboarding_states", ["user_id"], unique=True)

    if "onboarding_events" not in tables:
        op.create_table(
            "onboarding_events",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("event_name", sa.String(80), nullable=False),
            sa.Column("idempotency_key", sa.String(200)),
            sa.Column("properties", json_type, nullable=False, server_default="{}"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("idempotency_key", name="uq_onboarding_events_idempotency"),
        )
        op.create_index("ix_onboarding_events_user_id", "onboarding_events", ["user_id"])
        op.create_index("ix_onboarding_events_event_name", "onboarding_events", ["event_name"])

    if "user_feedback" not in tables:
        op.create_table(
            "user_feedback",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("category", sa.String(40), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("rating", sa.Integer()),
            sa.Column("page", sa.String(300)),
            sa.Column("context", json_type, nullable=False, server_default="{}"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_user_feedback_user_id", "user_feedback", ["user_id"])

    if "website_analyses" not in tables:
        op.create_table(
            "website_analyses",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("url", sa.String(1000), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("result", json_type),
            sa.Column("error", sa.Text()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("completed_at", sa.DateTime()),
        )
        op.create_index("ix_website_analyses_user_id", "website_analyses", ["user_id"])

    if "guided_campaign_states" not in tables:
        op.create_table(
            "guided_campaign_states",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("campaign_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("stage", sa.String(30), nullable=False, server_default="configuration"),
            sa.Column("payload", json_type, nullable=False, server_default="{}"),
            sa.Column("idempotency_key", sa.String(200)),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("idempotency_key", name="uq_guided_campaign_idempotency"),
        )
        op.create_index("ix_guided_campaign_states_user_id", "guided_campaign_states", ["user_id"])
        op.create_index("ix_guided_campaign_states_campaign_id", "guided_campaign_states", ["campaign_id"], unique=True)


def downgrade():
    bind = op.get_bind()
    tables = _tables(bind)
    for name in (
        "guided_campaign_states",
        "website_analyses",
        "user_feedback",
        "onboarding_events",
        "user_onboarding_states",
        "business_profiles",
    ):
        if name in tables:
            op.drop_table(name)
