"""Onboarding, business profile, demo, and guided campaign endpoints."""
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.services.auth import get_current_user
from app.services.onboarding_logic import FEEDBACK_CATEGORIES, GOALS, ROLES, TONES, VOLUME_RANGES
from app.services.onboarding_service import (
    create_guided_campaign,
    dismiss_guidance,
    explain_owned_lead,
    feature_enabled,
    get_guided_campaign,
    get_or_create_state,
    get_profile,
    get_website_analysis,
    launch_guided_campaign,
    progress_snapshot,
    reject_demo_action,
    require_enabled,
    research_owned_lead,
    reset_guidance,
    save_feedback,
    serialize_profile,
    serialize_state,
    start_website_analysis,
    suggest_icp,
    update_checklist_preferences,
    update_guided_campaign,
    update_profile,
    update_state,
    view_demo,
)

router = APIRouter(prefix="/api/onboarding", tags=["onboarding"])


class OnboardingUpdate(BaseModel):
    action: str
    step: Optional[int] = None
    draft: Optional[Dict[str, Any]] = None


class ProfileUpdate(BaseModel):
    company_name: Optional[str] = None
    website: Optional[str] = None
    industry: Optional[str] = None
    business_model: Optional[str] = None
    business_description: Optional[str] = None
    products_and_services: Optional[List[str]] = None
    value_proposition: Optional[str] = None
    ideal_customer_description: Optional[str] = None
    target_industries: Optional[List[str]] = None
    target_job_titles: Optional[List[str]] = None
    target_locations: Optional[List[str]] = None
    target_company_sizes: Optional[List[str]] = None
    customer_pain_points: Optional[List[str]] = None
    exclusion_criteria: Optional[str] = None
    outreach_goals: Optional[List[str]] = None
    email_tone: Optional[str] = None
    preferred_language: Optional[str] = None
    call_to_action: Optional[str] = None
    outreach_volume: Optional[str] = None
    role: Optional[str] = None


class WebsiteAnalysisRequest(BaseModel):
    url: str = Field(min_length=4, max_length=1000)
    force: bool = False


class IcpRequest(BaseModel):
    description: str = Field(min_length=8, max_length=2000)


class ChecklistPreference(BaseModel):
    minimized: Optional[bool] = None
    dismissed: Optional[bool] = None


class GuidanceDismiss(BaseModel):
    tip_id: str = Field(min_length=1, max_length=80)


class FeedbackRequest(BaseModel):
    category: str
    description: str
    rating: Optional[int] = None
    page: Optional[str] = None
    context: Optional[Dict[str, Any]] = None


class GuidedCampaignRequest(BaseModel):
    name: Optional[str] = None
    offering: Optional[str] = None
    objective: Optional[str] = None
    target_audience: Optional[str] = None
    target_locations: Optional[List[str]] = None
    target_industries: Optional[List[str]] = None
    target_job_titles: Optional[List[str]] = None
    target_company_sizes: Optional[List[str]] = None
    requested_lead_quantity: Optional[int] = Field(default=25, ge=1, le=100)
    subject_template: Optional[str] = None
    email_tone: Optional[str] = None


class GuidedCampaignPatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    stage: Optional[str] = None
    payload: Optional[Dict[str, Any]] = None


class LaunchRequest(BaseModel):
    confirm: bool = False
    acknowledge_warnings: bool = False


class DemoAction(BaseModel):
    action: str


@router.get("/config")
async def onboarding_config(current_user: User = Depends(get_current_user)):
    return {
        "enabled": feature_enabled(),
        "roles": list(ROLES),
        "goals": list(GOALS),
        "volumes": list(VOLUME_RANGES),
        "tones": list(TONES),
        "feedback_categories": list(FEEDBACK_CATEGORIES),
    }


@router.get("/state")
async def read_state(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    state = get_or_create_state(db, current_user)
    return serialize_state(state)


@router.put("/state")
async def write_state(
    body: OnboardingUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return update_state(db, current_user, body.action, body.step, body.draft)


@router.get("/profile")
async def read_profile(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_enabled()
    return serialize_profile(get_profile(db, current_user))


@router.put("/profile")
async def write_profile(
    body: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return update_profile(db, current_user, body.model_dump(exclude_unset=True))


@router.post("/website-analysis")
async def create_website_analysis(
    body: WebsiteAnalysisRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return start_website_analysis(db, current_user, body.url, body.force)


@router.get("/website-analysis/{analysis_id}")
async def read_website_analysis(
    analysis_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_enabled()
    return get_website_analysis(db, current_user, analysis_id)


@router.post("/icp/suggest")
async def suggest_icp_filters(
    body: IcpRequest,
    current_user: User = Depends(get_current_user),
):
    require_enabled()
    return suggest_icp(body.description)


@router.get("/progress")
async def read_progress(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not feature_enabled():
        return {"enabled": False, "show": False, "items": [], "complete": True}
    snapshot = progress_snapshot(db, current_user)
    snapshot["enabled"] = True
    return snapshot


@router.post("/progress")
async def write_progress(
    body: ChecklistPreference,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return update_checklist_preferences(db, current_user, body.minimized, body.dismissed)


@router.post("/guidance/dismiss")
async def dismiss_tip(
    body: GuidanceDismiss,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return dismiss_guidance(db, current_user, body.tip_id)


@router.post("/guidance/reset")
async def replay_guidance(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return reset_guidance(db, current_user)


@router.post("/feedback")
async def submit_feedback(
    body: FeedbackRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if body.category not in FEEDBACK_CATEGORIES:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="Choose a feedback category.")
    return save_feedback(db, current_user, body.model_dump())


@router.get("/demo")
async def read_demo(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return view_demo(db, current_user)


@router.post("/demo/action")
async def demo_action(body: DemoAction, current_user: User = Depends(get_current_user)):
    require_enabled()
    reject_demo_action(body.action)
    return {"allowed": True}


@router.post("/guided-campaigns")
async def post_guided_campaign(
    body: GuidedCampaignRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
):
    return create_guided_campaign(db, current_user, body.model_dump(exclude_unset=True), idempotency_key)


@router.get("/guided-campaigns/{guided_id}")
async def read_guided_campaign(
    guided_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_enabled()
    return get_guided_campaign(db, current_user, guided_id)


@router.patch("/guided-campaigns/{guided_id}")
async def patch_guided_campaign(
    guided_id: UUID,
    body: GuidedCampaignPatch,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return update_guided_campaign(db, current_user, guided_id, body.model_dump(exclude_unset=True))


@router.post("/guided-campaigns/{guided_id}/launch")
async def post_guided_launch(
    guided_id: UUID,
    body: LaunchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return await launch_guided_campaign(db, current_user, guided_id, body.confirm, body.acknowledge_warnings)


@router.get("/leads/{lead_id}/why")
async def why_lead(
    lead_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_enabled()
    return explain_owned_lead(db, current_user, lead_id)


@router.post("/leads/{lead_id}/research")
async def research_lead(
    lead_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return await research_owned_lead(db, current_user, lead_id)
