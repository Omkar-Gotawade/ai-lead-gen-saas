"""AI Discovery Session model."""
from sqlalchemy import Column, String, DateTime, Integer, Text
from sqlalchemy.dialects.postgresql import UUID, JSONB
from datetime import datetime
import uuid
from ..database import Base


class AiDiscoverySession(Base):
    """Tracks an AI Discovery session (business description → leads)."""

    __tablename__ = "ai_discovery_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=True, index=True)
    org_id  = Column(UUID(as_uuid=True), nullable=True, index=True)

    # User input
    business_description = Column(Text, nullable=False)
    max_leads = Column(Integer, default=25, nullable=False)

    # AI output
    icp_json         = Column(JSONB, nullable=True)   # ICP + strategies from LLM
    strategies_json  = Column(JSONB, nullable=True)   # Array of search strategy objects

    # Child job tracking
    discovery_job_ids = Column(JSONB, nullable=True)  # List of LeadDiscoveryJob UUIDs

    # Qualification output
    qualified_leads_json = Column(JSONB, nullable=True)  # Per-lead AI scores

    # Status: analyzing | discovering | qualifying | completed | failed
    status = Column(String(50), default="analyzing", nullable=False, index=True)
    error_message = Column(String(1000), nullable=True)

    # Stats
    leads_found  = Column(Integer, default=0)
    leads_scored = Column(Integer, default=0)

    # Timestamps
    created_at   = Column(DateTime, default=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)

    def __repr__(self):
        return (
            f"<AiDiscoverySession(id={self.id}, status={self.status}, "
            f"leads_found={self.leads_found})>"
        )
