"""LeadScore schemas."""
from pydantic import BaseModel, Field
from datetime import datetime
from uuid import UUID
from typing import Optional

class LeadScoreBase(BaseModel):
    person_confidence: int = 0
    email_confidence: int = 0
    overall_confidence: int = 0
    send_eligibility: str = Field(..., max_length=50)
    reason: Optional[str] = Field(None, max_length=500)

class LeadScoreResponse(LeadScoreBase):
    id: UUID
    contact_id: UUID
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
