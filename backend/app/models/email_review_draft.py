"""Persisted AI email draft model for human review enforcement."""
from datetime import datetime
import enum
import uuid

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.database import Base


class EmailReviewStatus(str, enum.Enum):
    """Review lifecycle status for AI-generated campaign email drafts."""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class EmailReviewDraft(Base):
    """Persisted AI-generated email draft awaiting or having completed human review."""

    __tablename__ = "email_review_drafts"
    __table_args__ = (
        UniqueConstraint(
            "campaign_lead_id",
            "step_index",
            name="uq_email_review_drafts_campaign_lead_step",
        ),
        Index("ix_email_review_drafts_org_status", "org_id", "status"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    campaign_id = Column(
        UUID(as_uuid=True),
        ForeignKey("campaigns.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    campaign_lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("campaign_leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    step_index = Column(Integer, nullable=False)

    subject = Column(String, nullable=False)
    body = Column(String, nullable=False)

    fallback_used = Column(Boolean, nullable=False, default=False)
    unsupported_claims = Column(JSONB, nullable=False, default=list)
    review_required = Column(Boolean, nullable=False, default=True)
    review_reasons = Column(JSONB, nullable=False, default=list)

    status = Column(
        String(32),
        nullable=False,
        default=EmailReviewStatus.PENDING.value,
        index=True,
    )
    reviewed_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at = Column(DateTime, nullable=True)

    in_reply_to = Column(String, nullable=True)
    references = Column(String, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )
