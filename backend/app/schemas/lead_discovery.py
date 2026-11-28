"""Pydantic schemas for Lead Discovery feature."""
from pydantic import BaseModel, Field, field_validator
from typing import Optional, List, Any, Dict
from datetime import datetime
import uuid
import json


# Request schemas
class LeadDiscoveryStartRequest(BaseModel):
    """Request to start a new lead discovery job."""
    keywords: str = Field(..., min_length=1, max_length=500,
                          description="Search keywords (e.g. 'VP Sales SaaS India')")
    location: Optional[str] = Field(None, max_length=200,
                                    description="Location filter (e.g. 'India', 'New York')")
    industry: Optional[str] = Field(None, max_length=200,
                                    description="Industry filter (e.g. 'SaaS')")
    job_title: Optional[str] = Field(None, max_length=200,
                                     description="Target role (e.g. 'Founder', 'VP Sales', 'CTO')")
    seniority: Optional[str] = Field(None, max_length=50,
                                     description="Seniority level: senior | manager | director | vp | c_suite | founder")
    company_size: Optional[str] = Field(None, max_length=50,
                                        description="Company size (e.g. '1-10', '11-50', '10-100')")
    limit: Optional[int] = Field(50, ge=1, le=500,
                                 description="Maximum number of leads to find")
    max_results: Optional[int] = Field(25, ge=1, le=100)  # deprecated alias
    # Pipeline selection
    pipeline: Optional[str] = Field("keyword", description="'keyword' (default) or 'people'")


class SaveLeadRequest(BaseModel):
    """Request to save a company card as a lead."""
    discovered_domain_id: uuid.UUID


# Response schemas
class LeadDiscoveryJobResponse(BaseModel):
    """Response for a lead discovery job."""
    id: uuid.UUID
    user_id: Optional[uuid.UUID] = None
    org_id: Optional[uuid.UUID] = None
    keywords: str
    location: Optional[str] = None
    industry: Optional[str] = None
    job_title: Optional[str] = None
    company_size: Optional[str] = None
    status: str
    domains_found: int
    domains_crawled: int
    leads_created: int
    # Sprint 2: quality breakdown
    leads_sendable: int = 0
    leads_verify_required: int = 0
    leads_rejected: int = 0
    hunter_credits_used: int = 0
    error_message: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class DiscoveredPersonInfo(BaseModel):
    """Decoded person metadata (parsed from company_description JSON)."""
    first_name: str = ""
    last_name: str = ""
    title: str = ""
    seniority: str = ""
    location: str = ""
    industry: str = ""
    source: str = ""
    company: str = ""


class DiscoveredDomainResponse(BaseModel):
    """Response for a discovered domain / person row."""
    id: uuid.UUID
    domain: str
    source_url: Optional[str] = None
    status: str
    company_name: Optional[str] = None
    company_description: Optional[str] = None
    emails_found: Optional[str] = None
    created_at: datetime

    # Decoded person metadata (populated by the validator below)
    person: Optional[DiscoveredPersonInfo] = None

    class Config:
        from_attributes = True

    @classmethod
    def from_orm(cls, obj: Any) -> "DiscoveredDomainResponse":
        instance = super().from_orm(obj)
        # Try to decode person metadata stored as JSON in company_description
        if instance.company_description:
            try:
                meta = json.loads(instance.company_description)
                if isinstance(meta, dict) and "first_name" in meta:
                    instance.person = DiscoveredPersonInfo(**{
                        k: meta.get(k, "") for k in DiscoveredPersonInfo.model_fields
                    })
            except Exception:
                pass
        return instance


class LeadDiscoveryStatusResponse(BaseModel):
    """Detailed status response for a lead discovery job."""
    job: LeadDiscoveryJobResponse
    discovered_domains: List[DiscoveredDomainResponse] = []
    progress_percent: int = Field(0, ge=0, le=100)


# ── Keyword Search Company Card schemas ──────────────────────────────────────

class DecisionMakerInfo(BaseModel):
    """Decision maker discovered for a company."""
    name: str = ""
    title: str = ""
    linkedin: str = ""
    source: str = ""


class CompanyCardResponse(BaseModel):
    """Structured company card returned by keyword search pipeline."""
    id: uuid.UUID
    domain: str
    company_name: Optional[str] = ""
    website: Optional[str] = ""
    industry: Optional[str] = ""
    employee_count: Optional[str] = ""
    headquarters: Optional[str] = ""
    description: Optional[str] = ""
    logo_url: Optional[str] = ""
    linkedin_company_url: Optional[str] = ""
    phone: Optional[str] = ""
    # social_links is stored as a JSON string in DB — validator parses it before type check
    social_links: Dict[str, str] = {}
    emails: List[str] = []
    decision_maker: Optional[DecisionMakerInfo] = None
    status: Optional[str] = ""
    created_at: datetime

    # Sprint 2 — contact enrichment
    best_email: Optional[str] = ""
    email_status: Optional[str] = ""       # verified|public|likely|risky|invalid|catch_all|unknown
    email_confidence: int = 0    # 0-100
    email_source: Optional[str] = ""       # crawled_public|pattern_mx|crawled_generic|unknown

    class Config:
        from_attributes = True

    @field_validator("social_links", mode="before")
    @classmethod
    def parse_social_links(cls, v: Any) -> Dict[str, str]:
        """Accept a JSON string or dict — always return a dict."""
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                return {}
        return v or {}

    @field_validator("email_confidence", mode="before")
    @classmethod
    def parse_email_confidence(cls, v: Any) -> int:
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0

    @classmethod
    def from_orm(cls, obj: Any) -> "CompanyCardResponse":
        instance = super().from_orm(obj)
        # Map DiscoveredDomain → card fields
        instance.website     = obj.source_url or f"https://{obj.domain}"
        instance.description = obj.company_description or ""
        instance.emails      = [e.strip() for e in (obj.emails_found or "").split(",") if e.strip()]

        # Decision maker
        if obj.decision_maker_name:
            instance.decision_maker = DecisionMakerInfo(
                name    = obj.decision_maker_name or "",
                title   = obj.decision_maker_title or "",
                linkedin = obj.decision_maker_linkedin or "",
                source  = obj.decision_maker_source or "",
            )
        else:
            instance.decision_maker = None

        # Sprint 2 email enrichment
        instance.best_email       = obj.best_email or ""
        instance.email_status     = obj.email_status or "unknown"
        # email_confidence already parsed by field_validator above
        instance.email_source     = obj.email_source or "unknown"

        return instance
