"""Campaign and sequence step schemas."""
from pydantic import BaseModel
from typing import Any, Dict, List, Optional
from uuid import UUID
from datetime import datetime


class SequenceStepBase(BaseModel):
    """Base sequence step schema."""
    step_index: int
    delay_days: int = 0
    subject_template: Optional[str] = ""
    body_template: str
    use_ai_generation: bool = False
    ai_tone: Optional[str] = 'professional'
    ai_goal: Optional[str] = 'schedule a meeting'
    product_description: Optional[str] = None
    is_ai_generated: bool = False


class SequenceStepCreate(SequenceStepBase):
    """Create sequence step."""
    pass


class SequenceStepUpdate(BaseModel):
    """Update sequence step."""
    step_index: Optional[int] = None
    delay_days: Optional[int] = None
    subject_template: Optional[str] = None
    body_template: Optional[str] = None
    use_ai_generation: Optional[bool] = None
    ai_tone: Optional[str] = None
    ai_goal: Optional[str] = None
    product_description: Optional[str] = None


class SequenceStepResponse(SequenceStepBase):
    """Sequence step response."""
    id: UUID
    campaign_id: UUID
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True


class CampaignBase(BaseModel):
    """Base campaign schema."""
    name: str
    description: Optional[str] = None


class CampaignCreate(CampaignBase):
    """Create campaign."""
    pass


class CampaignUpdate(BaseModel):
    """Update campaign."""
    name: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None


class CampaignResponse(CampaignBase):
    """Campaign response."""
    id: UUID
    user_id: UUID
    status: str
    steps_count: int = 0
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True


class CampaignWithSteps(CampaignResponse):
    """Campaign with its sequence steps."""
    steps: List[SequenceStepResponse] = []


class CampaignPreflightFinding(BaseModel):
    """A readiness check with its outcome and next step."""
    check: str
    title: str
    severity: str
    category: Optional[str] = None
    message: str
    action_label: Optional[str] = None
    action_path: Optional[str] = None


class CampaignPreflightResponse(BaseModel):
    """Campaign readiness summary returned before launch."""
    campaign_id: UUID
    ready: bool
    blocker_count: int
    warning_count: int
    enrolled_count: int
    sendable_count: int
    checked_at: Optional[datetime] = None
    quotas: Optional[Dict[str, Any]] = None
    findings: List[CampaignPreflightFinding]


class GenerateSequenceRequest(BaseModel):
    campaign_name: str
    product_name: str
    product_description: str
    target_audience: str
    campaign_goal: str
    tone: str
    number_of_steps: int


class GenerateSequenceResponse(BaseModel):
    campaign_id: UUID
    campaign_name: str
    steps: List[SequenceStepResponse]
