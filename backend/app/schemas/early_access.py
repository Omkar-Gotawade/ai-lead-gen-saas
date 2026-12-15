"""Pydantic schemas for Early Access applications, admin review, and invite acceptance."""
from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class EarlyAccessApplyRequest(BaseModel):
    """Public request schema for submitting an early-access application."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=255)
    company_name: Optional[str] = Field(None, max_length=255)
    role: Optional[str] = Field(None, max_length=120)
    use_case: Optional[str] = Field(None, max_length=2000)

    @field_validator("full_name")
    @classmethod
    def _validate_full_name(cls, value: str) -> str:
        cleaned = " ".join((value or "").split()).strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned


class EarlyAccessApplyResponse(BaseModel):
    """Public response after submitting an early-access application."""

    id: UUID
    status: str
    message: str
    created_at: datetime
    status_token: str


class EarlyAccessStatusResponse(BaseModel):
    """Minimal public status lookup response without sensitive details."""

    found: bool
    status: str
    message: str


class EarlyAccessAdminListItem(BaseModel):
    """Admin-facing early-access application representation (excludes token hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
    company_name: Optional[str] = None
    role: Optional[str] = None
    use_case: Optional[str] = None
    status: str
    reviewed_by: Optional[UUID] = None
    reviewed_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None
    invite_expires_at: Optional[datetime] = None
    invite_delivery_status: Optional[str] = None
    user_id: Optional[UUID] = None
    created_at: datetime


class EarlyAccessAdminListResponse(BaseModel):
    """Paginated admin list of early-access applications."""

    items: List[EarlyAccessAdminListItem]
    total: int
    page: int
    page_size: int


class EarlyAccessRejectRequest(BaseModel):
    """Optional rejection reason payload."""

    model_config = ConfigDict(extra="forbid")

    rejection_reason: Optional[str] = Field(None, max_length=1000)


class EarlyAccessApproveResponse(BaseModel):
    """Response after approving an early-access application."""

    application: EarlyAccessAdminListItem
    delivery_status: str
    message: str
    dev_invite_link: Optional[str] = None


class EarlyAccessRejectResponse(BaseModel):
    """Response after rejecting an early-access application."""

    application: EarlyAccessAdminListItem
    message: str


class AcceptInviteRequest(BaseModel):
    """Payload to accept an early-access invitation and create an account."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=16, max_length=512)
    password: str = Field(..., min_length=8, max_length=128)
    password_confirm: str = Field(..., min_length=8, max_length=128)


class RegistrationConfigResponse(BaseModel):
    """Public registration mode flags."""

    open_registration_enabled: bool
    early_access_only: bool
