"""Email model for storing contact emails."""
from sqlalchemy import Column, String, DateTime, Boolean, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from datetime import datetime
import uuid
import enum
from sqlalchemy import Enum as SQLEnum
from ..database import Base

class EmailStatus(str, enum.Enum):
    UNVERIFIED = "unverified"
    VALIDATED = "validated"
    RISKY = "risky"
    INVALID = "invalid"
    REJECTED = "rejected"

class EmailSource(str, enum.Enum):
    WEBSITE = "website"
    PUBLIC_PAGE = "public_page"
    SEARCH_RESULT = "search_result"
    PATTERN_INFERENCE = "pattern_inference"
    USER_IMPORT = "user_import"
    HUNTER = "hunter"

class ContactEmail(Base):
    """Email associated with a Lead (Contact)."""
    __tablename__ = "contact_emails"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    contact_id = Column(UUID(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    email = Column(String(255), nullable=False, index=True)
    
    source = Column(String(100), default=EmailSource.PATTERN_INFERENCE.value, nullable=False)
    status = Column(String(50), default=EmailStatus.UNVERIFIED.value, nullable=False)
    confidence = Column(String(10), nullable=True) # e.g. "94"
    
    is_generic = Column(Boolean, default=False, nullable=False)
    is_disposable = Column(Boolean, default=False, nullable=False)
    domain_exists = Column(Boolean, nullable=True)
    mx_exists = Column(Boolean, nullable=True)
    
    verification_status = Column(String(100), nullable=True)
    verification_reason = Column(String(1000), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    
    # Sprint 3: Verification extensions
    normalized_email = Column(String(255), nullable=True)
    syntax_valid = Column(Boolean, nullable=True)
    
    hunter_used = Column(Boolean, default=False, nullable=False)
    hunter_credit_used = Column(Boolean, default=False, nullable=False)
    hunter_checked_at = Column(DateTime, nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<ContactEmail(id={self.id}, email={self.email}, status={self.status})>"
