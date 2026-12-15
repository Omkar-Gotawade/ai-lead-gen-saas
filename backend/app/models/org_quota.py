"""Organization quota model for atomic rate and resource limiting."""
from datetime import datetime
import uuid

from sqlalchemy import CheckConstraint, Column, Date, DateTime, Integer, String, text
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


def _utc_today():
    return datetime.utcnow().date()


def _utc_month_start():
    return datetime.utcnow().date().replace(day=1)


class OrgQuota(Base):
    """Track resource quotas and daily/monthly usage per organization."""

    __tablename__ = "org_quotas"
    __table_args__ = (
        CheckConstraint(
            "emails_sent_this_period >= 0 AND discovery_used_this_month >= 0 "
            "AND discovery_reserved_this_month >= 0 AND ai_generations_today >= 0 "
            "AND ai_reserved_today >= 0",
            name="ck_org_quotas_non_negative_counters",
        ),
        CheckConstraint(
            "email_limit_per_period >= 0 AND max_active_campaigns >= 0 "
            "AND max_stored_leads >= 0 AND monthly_discovery_limit >= 0 "
            "AND max_sequence_steps >= 0 AND daily_ai_generation_limit >= 0",
            name="ck_org_quotas_non_negative_limits",
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), nullable=False, unique=True, index=True)

    # Email sending quota tracking
    emails_sent_this_period = Column(Integer, default=0, server_default="0", nullable=False)
    period_start = Column(Date, default=_utc_today, server_default=text("CURRENT_DATE"), nullable=False)
    email_limit_per_period = Column(Integer, default=30, server_default="30", nullable=False)
    period_type = Column(String(20), default="daily", server_default="daily", nullable=False)

    # Campaign, lead, and sequence-step limits
    max_active_campaigns = Column(Integer, default=2, server_default="2", nullable=False)
    max_stored_leads = Column(Integer, default=500, server_default="500", nullable=False)
    max_sequence_steps = Column(Integer, default=4, server_default="4", nullable=False)

    # Monthly lead discovery quota tracking (UTC calendar month)
    monthly_discovery_limit = Column(Integer, default=200, server_default="200", nullable=False)
    discovery_used_this_month = Column(Integer, default=0, server_default="0", nullable=False)
    discovery_reserved_this_month = Column(Integer, default=0, server_default="0", nullable=False)
    discovery_period_start = Column(
        Date,
        default=_utc_month_start,
        server_default=text("CURRENT_DATE"),
        nullable=False,
    )

    # Daily AI generation quota tracking (UTC day)
    daily_ai_generation_limit = Column(Integer, default=50, server_default="50", nullable=False)
    ai_generations_today = Column(Integer, default=0, server_default="0", nullable=False)
    ai_reserved_today = Column(Integer, default=0, server_default="0", nullable=False)
    ai_period_start = Column(
        Date,
        default=_utc_today,
        server_default=text("CURRENT_DATE"),
        nullable=False,
    )

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    @property
    def emails_remaining(self):
        """Calculate remaining emails in current period."""
        return max(0, self.email_limit_per_period - self.emails_sent_this_period)

    @property
    def is_quota_exceeded(self):
        """Check if email quota is exceeded."""
        return self.emails_sent_this_period >= self.email_limit_per_period

    @property
    def usage_percentage(self):
        """Calculate email usage percentage."""
        if self.email_limit_per_period == 0:
            return 100.0
        return (self.emails_sent_this_period / self.email_limit_per_period) * 100
