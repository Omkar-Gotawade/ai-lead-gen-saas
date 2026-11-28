"""ContactEmail schemas."""
from pydantic import BaseModel, Field
from datetime import datetime
from uuid import UUID
from typing import Optional

class ContactEmailBase(BaseModel):
    email: str = Field(..., max_length=255)
    source: str = Field(..., max_length=100)
    status: str = Field(..., max_length=50)
    confidence: Optional[str] = Field(None, max_length=10)
    
    is_generic: bool = False
    is_disposable: bool = False
    domain_exists: Optional[bool] = None
    mx_exists: Optional[bool] = None
    
    verification_status: Optional[str] = Field(None, max_length=100)
    verified_at: Optional[datetime] = None

class ContactEmailResponse(ContactEmailBase):
    id: UUID
    contact_id: UUID
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
