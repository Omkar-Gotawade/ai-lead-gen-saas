"""Lead model for storing lead information."""
from sqlalchemy import Column, String, DateTime, Text, Boolean, UniqueConstraint, ForeignKey, Integer
from sqlalchemy.dialects.postgresql import UUID, JSONB
from datetime import datetime
import uuid
from sqlalchemy.orm import relationship
from ..database import Base


class Lead(Base):
    """Lead model for storing lead/prospect information."""
    
    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint('org_id', 'email', name='uq_leads_org_email'),
    )
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), nullable=True, index=True)  # For future multi-tenant support
    first_name = Column(String(100), nullable=False)
    last_name = Column(String(100), nullable=False)
    full_name = Column(String(200), nullable=False)
    email = Column(String(255), nullable=False, index=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=True, index=True)
    company = Column(String(255), nullable=True)
    title = Column(String(255), nullable=True)
    industry = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    source = Column(String(100), nullable=True)  # e.g., "csv_upload", "manual", "api"
    source_url = Column(String(1000), nullable=True)
    enriched_data = Column(JSONB, nullable=True)  # Store enrichment data as JSON
    
    # v1: LinkedIn enrichment fields
    linkedin_url = Column(String(500), nullable=True)
    job_title = Column(String(255), nullable=True)
    seniority = Column(String(100), nullable=True)  # e.g., "Senior", "Manager", "Director"
    company_size = Column(String(100), nullable=True)  # e.g., "1-10", "11-50", "51-200"
    linkedin_headline = Column(String(500), nullable=True)
    
    # Enhanced fields for better email personalization
    location = Column(String(255), nullable=True)  # City, State/Country
    research_notes = Column(Text, nullable=True)  # Manual research findings for personalization
    
    # Week 3: Bounce and do-not-contact tracking
    do_not_contact = Column(Boolean, default=False, nullable=False, index=True)
    bounce_reason = Column(String(255), nullable=True)
    bounced_at = Column(DateTime, nullable=True)

    # Production safety flags (canonical DNC fields)
    is_do_not_contact = Column(Boolean, default=False, nullable=False, index=True)
    dnc_reason = Column(String(255), nullable=True)
    dnc_at = Column(DateTime, nullable=True)
    unsubscribed_at = Column(DateTime, nullable=True)

    # Sprint 2: Email enrichment fields
    email_status = Column(String(50), nullable=True)         # verified|public|likely|risky|invalid|catch_all|unknown
    email_confidence = Column(Integer, nullable=True, default=0)  # 0–100 integer
    email_source = Column(String(100), nullable=True)        # crawled_public|pattern_mx|unknown
    contact_phone = Column(String(100), nullable=True)       # extracted from website/footer
    linkedin_profile = Column(String(1000), nullable=True)   # decision maker personal LinkedIn URL
    last_verified_at = Column(DateTime, nullable=True)

    # Sprint 3: Confidence and Send Eligibility
    confidence_reasons = Column(JSONB, nullable=True)        # List of reasons contributing to score
    send_eligibility = Column(String(50), nullable=True)     # SENDABLE | VERIFY_REQUIRED | REJECTED
    eligibility_reason = Column(String(1000), nullable=True) # Reason for the eligibility status

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    # Relationships
    company_relation = relationship("Company", backref="leads", foreign_keys=[company_id])
    emails_relation = relationship("ContactEmail", backref="lead", cascade="all, delete-orphan")
    score_relation = relationship("LeadScore", backref="lead", uselist=False, cascade="all, delete-orphan")
    
    def __repr__(self):
        return f"<Lead(id={self.id}, name={self.full_name}, email={self.email})>"
