"""Persistent onboarding, business profile, feedback, and guided-campaign records."""
from datetime import datetime
import uuid

from sqlalchemy import Boolean, Column, DateTime, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.database import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


def _uuid():
    return uuid.uuid4()


class BusinessProfile(Base):
    """Confirmed business context for one user. Campaign settings override it."""

    __tablename__ = "business_profiles"

    id = Column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id = Column(UUID(as_uuid=True), nullable=False, unique=True, index=True)
    company_name = Column(String(255), nullable=True)
    website = Column(String(1000), nullable=True)
    industry = Column(String(255), nullable=True)
    business_model = Column(String(255), nullable=True)
    business_description = Column(Text, nullable=True)
    products_and_services = Column(JSONType, nullable=False, default=list)
    value_proposition = Column(Text, nullable=True)
    ideal_customer_description = Column(Text, nullable=True)
    target_industries = Column(JSONType, nullable=False, default=list)
    target_job_titles = Column(JSONType, nullable=False, default=list)
    target_locations = Column(JSONType, nullable=False, default=list)
    target_company_sizes = Column(JSONType, nullable=False, default=list)
    customer_pain_points = Column(JSONType, nullable=False, default=list)
    exclusion_criteria = Column(Text, nullable=True)
    outreach_goals = Column(JSONType, nullable=False, default=list)
    email_tone = Column(String(50), nullable=True)
    preferred_language = Column(String(50), nullable=True)
    call_to_action = Column(String(255), nullable=True)
    outreach_volume = Column(String(50), nullable=True)
    role = Column(String(50), nullable=True)
    completion_status = Column(String(20), nullable=False, default="draft")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class UserOnboardingState(Base):
    """Wizard progress. Existing users are not required to complete it."""

    __tablename__ = "user_onboarding_states"

    id = Column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id = Column(UUID(as_uuid=True), nullable=False, unique=True, index=True)
    status = Column(String(30), nullable=False, default="not_started")
    current_step = Column(Integer, nullable=False, default=1)
    completed_steps = Column(JSONType, nullable=False, default=list)
    draft = Column(JSONType, nullable=False, default=dict)
    origin = Column(String(40), nullable=False, default="new")
    version = Column(Integer, nullable=False, default=1)
    getting_started_dismissed = Column(Boolean, nullable=False, default=False)
    getting_started_minimized = Column(Boolean, nullable=False, default=False)
    guidance_dismissed = Column(JSONType, nullable=False, default=list)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    skipped_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class OnboardingEvent(Base):
    """Activation events. Milestone rows use a unique idempotency key."""

    __tablename__ = "onboarding_events"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_onboarding_events_idempotency"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    event_name = Column(String(80), nullable=False, index=True)
    idempotency_key = Column(String(200), nullable=True)
    properties = Column(JSONType, nullable=False, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class UserFeedback(Base):
    """Product feedback without credentials, mailbox secrets, or email bodies."""

    __tablename__ = "user_feedback"

    id = Column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    category = Column(String(40), nullable=False)
    description = Column(Text, nullable=False)
    rating = Column(Integer, nullable=True)
    page = Column(String(300), nullable=True)
    context = Column(JSONType, nullable=False, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class WebsiteAnalysisRecord(Base):
    """Stored website analysis for review. Confirming a profile is a separate write."""

    __tablename__ = "website_analyses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    url = Column(String(1000), nullable=False)
    status = Column(String(20), nullable=False, default="pending")
    result = Column(JSONType, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)


class GuidedCampaignState(Base):
    """Stage pointer for a real draft campaign. Demo data is not stored here."""

    __tablename__ = "guided_campaign_states"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_guided_campaign_idempotency"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    campaign_id = Column(UUID(as_uuid=True), nullable=False, unique=True, index=True)
    stage = Column(String(30), nullable=False, default="configuration")
    payload = Column(JSONType, nullable=False, default=dict)
    idempotency_key = Column(String(200), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
