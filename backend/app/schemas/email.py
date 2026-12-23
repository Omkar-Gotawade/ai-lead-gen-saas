"""Email-related Pydantic schemas."""
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field
from typing import Any, Dict, List, Optional
from uuid import UUID


class EmailGenerateRequest(BaseModel):
    """Request to generate email copy."""
    lead_id: UUID
    tone: Optional[str] = "professional"
    goal: Optional[str] = "schedule a meeting"
    product_description: Optional[str] = "our product or service"


class EmailGenerateResponse(BaseModel):
    """Generated email response with Human SDR Copywriter Agent metadata."""
    subject: str
    body: str
    research_notes: Optional[str] = None
    research_status: Optional[str] = None
    # A/B test metadata from Human SDR Copywriter Agent
    email_angle: Optional[str] = None                  # pain_point|curiosity|question|case_study|direct
    word_count: Optional[int] = None
    selected_subject: Optional[str] = None
    alternative_subjects: Optional[List[str]] = None
    quality_report: Optional[Dict[str, Any]] = None
    # Factuality & human-review metadata
    fallback_used: bool = False
    unsupported_claims: List[str] = Field(default_factory=list)
    review_required: bool = False
    review_reasons: List[str] = Field(default_factory=list)


class EmailReviewDraftResponse(BaseModel):
    """Persisted AI email draft awaiting or having completed human review."""
    id: UUID
    org_id: UUID
    campaign_id: UUID
    campaign_lead_id: UUID
    lead_id: UUID
    step_index: int
    subject: str
    body: str
    fallback_used: bool
    unsupported_claims: List[str] = Field(default_factory=list)
    review_required: bool
    review_reasons: List[str] = Field(default_factory=list)
    status: str
    reviewed_by: Optional[UUID] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class EmailSendRequest(BaseModel):
    """Request to send an email."""
    lead_id: UUID
    subject: str
    body: str


class EmailSendResponse(BaseModel):
    """Email send response."""
    queued: bool
    message: str


class EmailTestRequest(BaseModel):
    """Request to send a test email."""
    to_email: EmailStr
    subject: str
    body: str


class EmailProviderConnectRequest(BaseModel):
    """Request to connect email provider."""
    provider_type: str  # "smtp" or "sendgrid"
    from_name: str
    from_email: EmailStr
    
    # SMTP fields
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = None
    smtp_username: Optional[str] = None
    smtp_password: Optional[str] = None
    use_tls: Optional[bool] = True
    use_ssl: Optional[bool] = False
    
    # SendGrid fields
    sendgrid_api_key: Optional[str] = None
    sendgrid_webhook_public_key: Optional[str] = None


class EmailProviderResponse(BaseModel):
    """Email provider configuration response (without sensitive data)."""
    id: UUID
    provider_type: str
    from_name: str
    from_email: str
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = None
    smtp_username: Optional[str] = None
    configured: bool
    
    class Config:
        from_attributes = True
