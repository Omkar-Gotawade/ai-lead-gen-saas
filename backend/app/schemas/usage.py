"""Pydantic schemas for user usage summary and admin account/quota controls."""
from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class UsageSummaryResponse(BaseModel):
    """Real database-backed resource usage and limits for an organization."""

    org_id: str
    emails_sent: int
    email_limit: int
    configured_email_limit: int
    emails_remaining: int
    email_reset_at: str

    active_campaigns: int
    max_active_campaigns: int
    active_campaigns_remaining: int

    stored_leads: int
    max_stored_leads: int
    stored_leads_remaining: int

    discovery_used: int
    discovery_committed: int
    discovery_reserved: int
    monthly_discovery_limit: int
    discovery_remaining: int
    discovery_reset_at: str

    max_sequence_steps: int
    max_campaign_steps_used: int

    ai_generations_used: int
    ai_generations_committed: int
    ai_generations_reserved: int
    daily_ai_generation_limit: int
    ai_generations_remaining: int
    ai_reset_at: str

    period_type: str
    period_start: str
    discovery_period_start: str
    ai_period_start: str


class AdminAccountItem(BaseModel):
    """Admin-facing user account summary (never exposes password/token hashes)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: Optional[str] = None
    role: str
    is_active: bool
    created_at: datetime


class AdminAccountListResponse(BaseModel):
    """Paginated list of user accounts for admin review."""

    items: List[AdminAccountItem]
    total: int
    page: int
    page_size: int


class AdminAccountDetailResponse(BaseModel):
    """Detailed admin account view paired with real-time quota usage."""

    account: AdminAccountItem
    usage: UsageSummaryResponse


class AdminQuotaUpdateRequest(BaseModel):
    """Validated per-account quota limit updates (non-negative with safe upper caps)."""

    model_config = ConfigDict(extra="forbid")

    email_limit_per_period: Optional[int] = Field(None, ge=0, le=5000)
    max_active_campaigns: Optional[int] = Field(None, ge=0, le=100)
    max_stored_leads: Optional[int] = Field(None, ge=0, le=100000)
    monthly_discovery_limit: Optional[int] = Field(None, ge=0, le=50000)
    max_sequence_steps: Optional[int] = Field(None, ge=0, le=20)
    daily_ai_generation_limit: Optional[int] = Field(None, ge=0, le=5000)


class AdminAccountStatusUpdateRequest(BaseModel):
    """Account suspend/reactivate payload requiring explicit confirmation to suspend."""

    model_config = ConfigDict(extra="forbid")

    is_active: bool
    confirm: bool = False
    reason: Optional[str] = Field(None, max_length=500)
