"""Sending log model for tracking email sends."""
from sqlalchemy import Column, String, DateTime, Integer, Enum as SQLEnum, ForeignKey, UniqueConstraint, Index
from sqlalchemy.dialects.postgresql import UUID
from datetime import datetime
import uuid
import enum

from app.database import Base


class SendStatus(str, enum.Enum):
    """Email send status."""
    QUEUED = "queued"
    CLAIMED = "claimed"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    AMBIGUOUS = "ambiguous"


class SendingLog(Base):
    """Email sending log."""
    __tablename__ = "sending_logs"
    __table_args__ = (
        UniqueConstraint("campaign_lead_id", "step_index", name="uq_sending_logs_campaign_lead_step"),
        Index("ix_sending_logs_user_delivered_at", "user_id", "delivered_at"),
        Index("ix_sending_logs_user_bounced_at", "user_id", "bounced_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    lead_id = Column(UUID(as_uuid=True), nullable=True, index=True)

    # Deduplication tracking
    message_id = Column(String, nullable=True, index=True, unique=True)

    # Threading: campaign context for thread-anchor lookups
    campaign_id = Column(UUID(as_uuid=True), nullable=True, index=True)
    campaign_lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("campaign_leads.id", ondelete="SET NULL"),
        nullable=True,
    )
    provider_settings_id = Column(
        UUID(as_uuid=True),
        ForeignKey("email_provider_settings.id", ondelete="SET NULL"),
        nullable=True,
    )
    step_index = Column(Integer, nullable=True)
    provider_message_id = Column(String, nullable=True)
    provider_request_id = Column(String, nullable=True)
    provider_event_message_id = Column(String, nullable=True)

    provider_type = Column(String, nullable=False)
    to_email = Column(String, nullable=False)
    subject = Column(String, nullable=False)
    body = Column(String, nullable=True)

    status = Column(SQLEnum(SendStatus), default=SendStatus.QUEUED, nullable=False)
    error_message = Column(String, nullable=True)
    retry_count = Column(Integer, nullable=False, default=0)
    failed_at = Column(DateTime, nullable=True)
    sent_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)
    bounced_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

