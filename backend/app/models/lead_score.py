"""Lead Score model for determining send eligibility."""
from sqlalchemy import Column, String, Integer, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from datetime import datetime
import uuid
import enum
from ..database import Base

class SendEligibility(str, enum.Enum):
    SENDABLE = "SENDABLE"
    VERIFY_REQUIRED = "VERIFY_REQUIRED"
    REJECTED = "REJECTED"

class LeadScore(Base):
    """Score and eligibility details for a Lead."""
    __tablename__ = "lead_scores"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    contact_id = Column(UUID(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    
    person_confidence = Column(Integer, default=0, nullable=False)
    email_confidence = Column(Integer, default=0, nullable=False)
    overall_confidence = Column(Integer, default=0, nullable=False)
    
    send_eligibility = Column(String(50), default=SendEligibility.VERIFY_REQUIRED.value, nullable=False)
    reason = Column(String(500), nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<LeadScore(id={self.id}, contact_id={self.contact_id}, eligibility={self.send_eligibility})>"
