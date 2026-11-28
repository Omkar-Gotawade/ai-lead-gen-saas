"""Discovered Domain model for tracking domains found during lead discovery."""
from sqlalchemy import Column, String, DateTime, Text, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from datetime import datetime
import uuid
from ..database import Base


class DiscoveredDomain(Base):
    """Model for storing discovered domains during lead search."""
    
    __tablename__ = "discovered_domains"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    discovery_job_id = Column(UUID(as_uuid=True), ForeignKey("lead_discovery_jobs.id"), nullable=False, index=True)
    
    # Domain information
    domain = Column(String(500), nullable=False, index=True)
    source_url = Column(String(1000), nullable=True)
    
    # Crawling status: pending, crawled, failed
    status = Column(String(50), default="pending", nullable=False, index=True)
    
    # Basic extracted data
    company_name = Column(String(500), nullable=True)
    company_description = Column(Text, nullable=True)
    emails_found = Column(Text, nullable=True)  # Comma-separated list
    raw_content = Column(Text, nullable=True)   # Raw scraped content

    # Company enrichment fields (Sprint 1)
    industry = Column(String(255), nullable=True)
    employee_count = Column(String(100), nullable=True)
    headquarters = Column(String(500), nullable=True)
    logo_url = Column(String(1000), nullable=True)
    linkedin_company_url = Column(String(1000), nullable=True)
    phone = Column(String(100), nullable=True)
    social_links = Column(Text, nullable=True)  # JSON string

    # Decision maker fields (Sprint 1)
    decision_maker_name = Column(String(255), nullable=True)
    decision_maker_title = Column(String(255), nullable=True)
    decision_maker_linkedin = Column(String(1000), nullable=True)
    decision_maker_source = Column(String(255), nullable=True)

    # Sprint 2: Email enrichment verdict
    best_email = Column(String(255), nullable=True)      # Best discovered email
    email_status = Column(String(50), nullable=True)     # verified|public|likely|risky|invalid|catch_all|unknown
    email_confidence = Column(String(10), nullable=True) # "0"–"100"
    email_source = Column(String(100), nullable=True)    # crawled_public|pattern_mx|unknown

    # Sprint 3: Verification tracking
    send_eligibility = Column(String(50), nullable=True)
    eligibility_reason = Column(String(1000), nullable=True)
    confidence_reasons = Column(JSONB, nullable=True)
    validation_data = Column(JSONB, nullable=True)

    # Error tracking
    error_message = Column(String(1000), nullable=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    crawled_at = Column(DateTime, nullable=True)
    
    def __repr__(self):
        return f"<DiscoveredDomain(id={self.id}, domain={self.domain}, status={self.status})>"
