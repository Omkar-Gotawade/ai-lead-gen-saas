"""Database-backed onboarding workflow. Campaign sending stays in the campaign routes."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.campaign import Campaign, CampaignStatus
from app.models.email_provider import EmailProviderSettings
from app.models.lead import Lead
from app.models.onboarding import (
    BusinessProfile,
    GuidedCampaignState,
    OnboardingEvent,
    UserFeedback,
    UserOnboardingState,
    WebsiteAnalysisRecord,
)
from app.models.sequence_step import SequenceStep
from app.models.user import User
from app.services.onboarding_logic import (
    ONBOARDING_VERSION,
    apply_onboarding_action,
    assert_demo_action_allowed,
    build_checklist,
    demo_payload,
    explain_lead_match,
    generation_context_from_profile,
    initial_status_for_account,
    milestone_key,
    profile_is_complete,
    sanitize_feedback_context,
    show_welcome,
    step_event_key,
    suggest_filters_from_description,
)
from app.services.rate_limiter import enforce_rate_limit
from app.services.website_analysis import WebsiteAnalysisError, analyze_business_website

logger = logging.getLogger(__name__)

STAGES = ("configuration", "discovery", "research", "emails", "review")
PROFILE_FIELDS = (
    "company_name",
    "website",
    "industry",
    "business_model",
    "business_description",
    "products_and_services",
    "value_proposition",
    "ideal_customer_description",
    "target_industries",
    "target_job_titles",
    "target_locations",
    "target_company_sizes",
    "customer_pain_points",
    "exclusion_criteria",
    "outreach_goals",
    "email_tone",
    "preferred_language",
    "call_to_action",
    "outreach_volume",
    "role",
)
LIST_FIELDS = {
    "products_and_services",
    "target_industries",
    "target_job_titles",
    "target_locations",
    "target_company_sizes",
    "customer_pain_points",
    "outreach_goals",
}


def feature_enabled() -> bool:
    return bool(getattr(settings, "ONBOARDING_ENABLED", True))


def require_enabled() -> None:
    if not feature_enabled():
        raise HTTPException(status_code=404, detail="Onboarding is disabled.")


def get_or_create_state(db: Session, user: User) -> UserOnboardingState:
    state = db.query(UserOnboardingState).filter(UserOnboardingState.user_id == user.id).first()
    if state:
        return state
    has_activity = _user_has_activity(db, user.id)
    now = datetime.utcnow()
    state = UserOnboardingState(
        user_id=user.id,
        status=initial_status_for_account(has_activity),
        current_step=1,
        completed_steps=[],
        draft={},
        origin="existing_activity" if has_activity else "new",
        version=ONBOARDING_VERSION,
        getting_started_dismissed=has_activity,
        getting_started_minimized=False,
        guidance_dismissed=[],
        skipped_at=now if has_activity else None,
        updated_at=now,
    )
    db.add(state)
    db.commit()
    db.refresh(state)
    return state


def serialize_state(state: UserOnboardingState) -> Dict[str, Any]:
    status = state.status or "not_started"
    return {
        "enabled": feature_enabled(),
        "status": status,
        "current_step": state.current_step or 1,
        "completed_steps": list(state.completed_steps or []),
        "draft": state.draft or {},
        "origin": state.origin,
        "version": state.version or ONBOARDING_VERSION,
        "show_welcome": show_welcome(status, feature_enabled()),
        "getting_started_dismissed": bool(state.getting_started_dismissed),
        "getting_started_minimized": bool(state.getting_started_minimized),
        "guidance_dismissed": list(state.guidance_dismissed or []),
        "started_at": _iso(state.started_at),
        "completed_at": _iso(state.completed_at),
        "skipped_at": _iso(state.skipped_at),
        "updated_at": _iso(state.updated_at),
    }


def update_state(db: Session, user: User, action: str, step: Optional[int], draft: Optional[dict]) -> Dict[str, Any]:
    require_enabled()
    state = get_or_create_state(db, user)
    current = {
        "status": state.status,
        "current_step": state.current_step,
        "completed_steps": list(state.completed_steps or []),
    }
    try:
        nxt = apply_onboarding_action(current, action, step)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    previous = state.status
    state.status = nxt["status"]
    state.current_step = nxt["current_step"]
    state.completed_steps = nxt["completed_steps"]
    state.version = ONBOARDING_VERSION
    if draft is not None:
        merged = dict(state.draft or {})
        merged.update(draft)
        state.draft = merged
    now = datetime.utcnow()
    state.updated_at = now
    if action == "start" and not state.started_at:
        state.started_at = now
    if nxt["status"] == "skipped" and not state.skipped_at:
        state.skipped_at = now
    if nxt["status"] == "completed" and not state.completed_at:
        state.completed_at = now
    db.commit()
    db.refresh(state)

    if action == "start" and previous == "not_started":
        record_event(db, user.id, "onboarding_started", {})
    elif action == "resume":
        record_event(db, user.id, "onboarding_resumed", {"step": state.current_step})
    elif action == "skip":
        record_event(db, user.id, "onboarding_skipped", {}, milestone_key(str(user.id), "onboarding_skipped"))
    elif action == "complete":
        record_event(db, user.id, "onboarding_completed", {}, milestone_key(str(user.id), "onboarding_completed"))
    elif action == "save_step" and step:
        record_event(
            db,
            user.id,
            "onboarding_step_completed",
            {"step": step},
            step_event_key(str(user.id), step),
        )
    return serialize_state(state)


def get_profile(db: Session, user: User) -> BusinessProfile:
    profile = db.query(BusinessProfile).filter(BusinessProfile.user_id == user.id).first()
    if profile:
        return profile
    profile = BusinessProfile(user_id=user.id, completion_status="draft", **{field: [] for field in LIST_FIELDS})
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def serialize_profile(profile: BusinessProfile) -> Dict[str, Any]:
    data = {"id": str(profile.id), "user_id": str(profile.user_id), "completion_status": profile.completion_status}
    for field in PROFILE_FIELDS:
        value = getattr(profile, field)
        if field in LIST_FIELDS:
            data[field] = list(value or [])
        else:
            data[field] = value or ""
    data["updated_at"] = _iso(profile.updated_at)
    return data


def update_profile(db: Session, user: User, payload: Dict[str, Any]) -> Dict[str, Any]:
    require_enabled()
    profile = get_profile(db, user)
    created = profile.completion_status == "draft" and not profile.company_name
    for field in PROFILE_FIELDS:
        if field not in payload or payload[field] is None:
            continue
        value = payload[field]
        if field in LIST_FIELDS:
            if not isinstance(value, list):
                raise HTTPException(status_code=422, detail=f"{field} must be a list.")
            value = [str(item).strip()[:300] for item in value if str(item).strip()][:25]
        elif isinstance(value, str):
            value = value.strip()[:4000]
        setattr(profile, field, value)
    snapshot = serialize_profile(profile)
    profile.completion_status = "complete" if profile_is_complete(snapshot) else "draft"
    profile.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(profile)
    event = "business_profile_created" if created and profile.company_name else "business_profile_updated"
    key = milestone_key(str(user.id), event) if event == "business_profile_created" else None
    if event == "business_profile_created" and not created:
        event = "business_profile_updated"
        key = None
    if profile.company_name or event == "business_profile_updated":
        record_event(db, user.id, event, {"completion_status": profile.completion_status}, key)
    return serialize_profile(profile)


def profile_context(db: Session, user_id) -> Dict[str, Any]:
    profile = db.query(BusinessProfile).filter(BusinessProfile.user_id == user_id).first()
    if not profile:
        return {}
    return serialize_profile(profile)


def describe_offer(db: Session, user_id, explicit: Optional[str]) -> str:
    return generation_context_from_profile(profile_context(db, user_id), explicit)


def record_event(db: Session, user_id, name: str, properties: Optional[dict] = None, idempotency_key: Optional[str] = None):
    key = idempotency_key or milestone_key(str(user_id), name)
    if key:
        existing = db.query(OnboardingEvent).filter(OnboardingEvent.idempotency_key == key).first()
        if existing:
            return existing
    event = OnboardingEvent(
        user_id=user_id,
        event_name=name[:80],
        idempotency_key=key,
        properties=sanitize_feedback_context(properties or {}),
        created_at=datetime.utcnow(),
    )
    db.add(event)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return db.query(OnboardingEvent).filter(OnboardingEvent.idempotency_key == key).first()
    return event


def progress_snapshot(db: Session, user: User) -> Dict[str, Any]:
    state = get_or_create_state(db, user)
    profile = db.query(BusinessProfile).filter(BusinessProfile.user_id == user.id).first()
    profile_data = serialize_profile(profile) if profile else {}
    campaign_count = db.query(Campaign).filter(Campaign.user_id == user.id).count()
    launched = db.query(Campaign).filter(
        Campaign.user_id == user.id,
        Campaign.status == CampaignStatus.ACTIVE,
    ).count()
    lead_count = db.query(Lead).filter(Lead.org_id == user.id).count()
    researched = db.query(Lead).filter(
        Lead.org_id == user.id,
        Lead.research_notes.isnot(None),
        Lead.research_notes != "",
    ).count()
    from app.models.sequence_step import SequenceStep as Step
    from app.models.onboarding import OnboardingEvent
    generated_step = db.query(Step).join(Campaign, Campaign.id == Step.campaign_id).filter(
        Campaign.user_id == user.id,
        Step.is_ai_generated.is_(True),
    ).count() > 0
    generated_event = db.query(OnboardingEvent.id).filter(
        OnboardingEvent.user_id == user.id,
        OnboardingEvent.event_name == "first_email_generated",
    ).first()
    email_ready = bool(generated_step or generated_event)
    mailbox = db.query(EmailProviderSettings).filter(EmailProviderSettings.user_id == user.id).first()
    preflight_ready = False
    latest = db.query(Campaign).filter(Campaign.user_id == user.id).order_by(Campaign.created_at.desc()).first()
    if latest:
        try:
            from app.routes.campaigns import _campaign_preflight
            preflight_ready = bool(_campaign_preflight(db, latest, user).get("ready"))
        except Exception:
            logger.warning("Preflight could not be summarized for getting-started progress", exc_info=True)
            preflight_ready = False
    signals = {
        "profile_complete": profile_is_complete(profile_data) if profile_data else False,
        "campaign_count": campaign_count,
        "lead_count": lead_count,
        "researched_lead_count": researched,
        "email_ready": email_ready,
        "mailbox_connected": mailbox is not None,
        "preflight_ready": preflight_ready,
        "campaign_launched": launched > 0,
    }
    checklist = build_checklist(signals)
    _sync_milestones(db, user.id, signals)
    checklist["dismissed"] = bool(state.getting_started_dismissed)
    checklist["minimized"] = bool(state.getting_started_minimized)
    checklist["show"] = feature_enabled() and not state.getting_started_dismissed and not checklist["complete"]
    return checklist


def update_checklist_preferences(db: Session, user: User, minimized: Optional[bool], dismissed: Optional[bool]) -> Dict[str, Any]:
    require_enabled()
    state = get_or_create_state(db, user)
    if minimized is not None:
        state.getting_started_minimized = bool(minimized)
    if dismissed is not None:
        state.getting_started_dismissed = bool(dismissed)
    state.updated_at = datetime.utcnow()
    db.commit()
    return progress_snapshot(db, user)


def dismiss_guidance(db: Session, user: User, tip_id: str) -> Dict[str, Any]:
    require_enabled()
    state = get_or_create_state(db, user)
    tips = list(state.guidance_dismissed or [])
    if tip_id and tip_id not in tips:
        tips.append(tip_id[:80])
    state.guidance_dismissed = tips
    state.updated_at = datetime.utcnow()
    db.commit()
    return {"guidance_dismissed": tips}


def reset_guidance(db: Session, user: User) -> Dict[str, Any]:
    require_enabled()
    state = get_or_create_state(db, user)
    state.guidance_dismissed = []
    state.updated_at = datetime.utcnow()
    db.commit()
    return {"guidance_dismissed": []}


def save_feedback(db: Session, user: User, payload: Dict[str, Any]) -> Dict[str, Any]:
    require_enabled()
    enforce_rate_limit("feedback", str(user.id))
    description = str(payload.get("description") or "").strip()
    if len(description) < 4:
        raise HTTPException(status_code=422, detail="Describe the feedback in a few words.")
    if len(description) > 4000:
        raise HTTPException(status_code=422, detail="Feedback is too long.")
    rating = payload.get("rating")
    if rating is not None and rating not in (1, 2, 3, 4, 5):
        raise HTTPException(status_code=422, detail="Rating must be between 1 and 5.")
    feedback = UserFeedback(
        user_id=user.id,
        category=str(payload.get("category") or "general")[:40],
        description=description,
        rating=rating,
        page=str(payload.get("page") or "")[:300] or None,
        context=sanitize_feedback_context(payload.get("context") or {}),
        created_at=datetime.utcnow(),
    )
    db.add(feedback)
    db.commit()
    db.refresh(feedback)
    record_event(db, user.id, "feedback_submitted", {"category": feedback.category, "feedback_id": str(feedback.id)})
    return {"id": str(feedback.id), "category": feedback.category, "created_at": _iso(feedback.created_at)}


def start_website_analysis(db: Session, user: User, url: str, force: bool = False) -> Dict[str, Any]:
    require_enabled()
    enforce_rate_limit("website_analysis", str(user.id))
    normalized = url.strip()
    if not force:
        recent = (
            db.query(WebsiteAnalysisRecord)
            .filter(
                WebsiteAnalysisRecord.user_id == user.id,
                WebsiteAnalysisRecord.url == normalized,
                WebsiteAnalysisRecord.status == "completed",
                WebsiteAnalysisRecord.created_at >= datetime.utcnow() - timedelta(minutes=15),
            )
            .order_by(WebsiteAnalysisRecord.created_at.desc())
            .first()
        )
        if recent and recent.result:
            return _analysis_response(recent)

    try:
        from app.services.quota import (
            QuotaExceededError,
            commit_ai_generation_quota,
            raise_quota_http_error,
            release_ai_generation_quota,
            reserve_ai_generation_quota,
        )

        reserve_ai_generation_quota(db, user.id, count=1)
    except QuotaExceededError as exc:
        raise_quota_http_error(exc)

    record = WebsiteAnalysisRecord(user_id=user.id, url=normalized[:1000], status="pending", created_at=datetime.utcnow())
    db.add(record)
    db.commit()
    db.refresh(record)
    record_event(db, user.id, "website_analysis_started", {"analysis_id": str(record.id)})
    try:
        result = analyze_business_website(normalized)
        commit_ai_generation_quota(db, user.id, count=1)
        record.status = "completed"
        record.result = result
        record.url = (result.get("source_urls") or [normalized])[0][:1000]
        record.completed_at = datetime.utcnow()
        record.error = None
        db.commit()
        record_event(
            db,
            user.id,
            "website_analysis_completed",
            {"analysis_id": str(record.id)},
            f"{user.id}:website_analysis_completed:{record.id}",
        )
    except WebsiteAnalysisError as exc:
        release_ai_generation_quota(db, user.id, count=1)
        record.status = "failed"
        record.error = str(exc)[:500]
        record.completed_at = datetime.utcnow()
        db.commit()
        record_event(
            db,
            user.id,
            "website_analysis_failed",
            {"analysis_id": str(record.id)},
            f"{user.id}:website_analysis_failed:{record.id}",
        )
    db.refresh(record)
    return _analysis_response(record)


def get_website_analysis(db: Session, user: User, analysis_id: UUID) -> Dict[str, Any]:
    record = db.query(WebsiteAnalysisRecord).filter(
        WebsiteAnalysisRecord.id == analysis_id,
        WebsiteAnalysisRecord.user_id == user.id,
    ).first()
    if not record:
        raise HTTPException(status_code=404, detail="Website analysis not found.")
    return _analysis_response(record)


def create_guided_campaign(db: Session, user: User, payload: Dict[str, Any], idempotency_key: Optional[str]) -> Dict[str, Any]:
    require_enabled()
    scoped_key = f"{user.id}:{idempotency_key}" if idempotency_key else None
    if scoped_key:
        existing = db.query(GuidedCampaignState).filter(
            GuidedCampaignState.user_id == user.id,
            GuidedCampaignState.idempotency_key == scoped_key,
        ).first()
        if existing:
            return serialize_guided(db, user, existing)

    profile = db.query(BusinessProfile).filter(BusinessProfile.user_id == user.id).first()
    profile_data = serialize_profile(profile) if profile else {}
    name = str(payload.get("name") or "").strip() or _default_campaign_name(profile_data)
    description = _campaign_description(payload, profile_data)
    campaign = Campaign(
        user_id=user.id,
        name=name[:200],
        description=description[:4000],
        status=CampaignStatus.DRAFT,
    )
    db.add(campaign)
    db.flush()
    offering = str(payload.get("offering") or profile_data.get("value_proposition") or profile_data.get("business_description") or "").strip()
    step = SequenceStep(
        campaign_id=campaign.id,
        step_index=1,
        delay_days=0,
        subject_template=str(payload.get("subject_template") or "A note for {{company}}")[:500],
        body_template=_starter_body(offering),
        stop_on_reply=True,
        use_ai_generation=False,
        ai_tone=str(payload.get("email_tone") or profile_data.get("email_tone") or "professional")[:50],
        ai_goal=str(payload.get("objective") or "schedule a meeting")[:120],
        product_description=offering[:2000] or None,
        is_ai_generated=False,
    )
    state = GuidedCampaignState(
        user_id=user.id,
        campaign_id=campaign.id,
        stage="configuration",
        payload=_guided_payload(payload, profile_data),
        idempotency_key=scoped_key,
    )
    db.add(step)
    db.add(state)
    db.commit()
    db.refresh(state)
    note_campaign_created(db, user.id)
    return serialize_guided(db, user, state)


def update_guided_campaign(db: Session, user: User, guided_id: UUID, payload: Dict[str, Any]) -> Dict[str, Any]:
    require_enabled()
    state = _owned_guided(db, user, guided_id)
    campaign = _owned_campaign(db, user, state.campaign_id)
    if payload.get("name"):
        campaign.name = str(payload["name"]).strip()[:200]
    if payload.get("description") is not None:
        campaign.description = str(payload.get("description") or "")[:4000]
    stage = payload.get("stage")
    if stage:
        if stage not in STAGES:
            raise HTTPException(status_code=422, detail="Unknown guided stage.")
        state.stage = stage
    merged = dict(state.payload or {})
    extra = payload.get("payload") or {}
    if not isinstance(extra, dict):
        raise HTTPException(status_code=422, detail="Guided payload must be an object.")
    merged.update(extra)
    state.payload = merged
    state.updated_at = datetime.utcnow()
    campaign.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(state)
    return serialize_guided(db, user, state)


def get_guided_campaign(db: Session, user: User, guided_id: UUID) -> Dict[str, Any]:
    state = _owned_guided(db, user, guided_id)
    return serialize_guided(db, user, state)


async def launch_guided_campaign(db: Session, user: User, guided_id: UUID, confirm: bool, acknowledge_warnings: bool):
    require_enabled()
    if not confirm:
        raise HTTPException(status_code=400, detail="Explicit confirmation is required before launch.")
    state = _owned_guided(db, user, guided_id)
    campaign = _owned_campaign(db, user, state.campaign_id)
    if campaign.status == CampaignStatus.ACTIVE:
        return {"status": "already_active", "campaign_id": str(campaign.id), "sent": False}
    from app.routes.campaigns import ActivateCampaignRequest, _campaign_preflight, activate_campaign

    preflight = _campaign_preflight(db, campaign, user)
    if not preflight.get("ready"):
        raise HTTPException(status_code=409, detail={"message": "Critical readiness issues block launch.", "preflight": preflight})
    if preflight.get("warning_count") and not acknowledge_warnings:
        raise HTTPException(
            status_code=409,
            detail={"message": "Acknowledge readiness warnings before launching.", "preflight": preflight},
        )
    result = await activate_campaign(
        str(campaign.id),
        user,
        db,
        request=ActivateCampaignRequest(acknowledge_warnings=acknowledge_warnings),
    )
    state.stage = "review"
    state.updated_at = datetime.utcnow()
    db.commit()
    note_campaign_launched(db, user.id)
    return {"status": "launched", "campaign_id": str(campaign.id), "activation": result}


def explain_owned_lead(db: Session, user: User, lead_id: UUID) -> Dict[str, Any]:
    lead = db.query(Lead).filter(Lead.id == lead_id, Lead.org_id == user.id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found.")
    profile = db.query(BusinessProfile).filter(BusinessProfile.user_id == user.id).first()
    targeting = serialize_profile(profile) if profile else {}
    explanation = explain_lead_match(
        {
            "title": lead.title or lead.job_title,
            "job_title": lead.job_title,
            "industry": lead.industry,
            "location": lead.location,
            "company_size": lead.company_size,
            "company": lead.company,
        },
        targeting,
    )
    return {"lead_id": str(lead.id), **explanation}


async def research_owned_lead(db: Session, user: User, lead_id: UUID) -> Dict[str, Any]:
    require_enabled()
    enforce_rate_limit("email_generation", str(user.id))
    lead = db.query(Lead).filter(Lead.id == lead_id, Lead.org_id == user.id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found.")
    from app.services.lead_research_service import research_lead_with_status
    from app.services.quota import (
        QuotaExceededError,
        commit_ai_generation_quota,
        raise_quota_http_error,
        release_ai_generation_quota,
        reserve_ai_generation_quota,
    )

    try:
        reserve_ai_generation_quota(db, user.id, count=1)
    except QuotaExceededError as exc:
        raise_quota_http_error(exc)

    try:
        notes, status = await research_lead_with_status(lead)
        commit_ai_generation_quota(db, user.id, count=1)
    except Exception:
        release_ai_generation_quota(db, user.id, count=1)
        raise
    if notes:
        lead.research_notes = notes
        db.commit()
        db.refresh(lead)
        record_event(db, user.id, "first_research_completed", {"lead_id": str(lead.id)}, milestone_key(str(user.id), "first_research_completed"))
    return {
        "lead_id": str(lead.id),
        "research_notes": lead.research_notes,
        "research_status": status,
        "saved": bool(notes),
    }


def view_demo(db: Session, user: User) -> Dict[str, Any]:
    require_enabled()
    record_event(db, user.id, "demo_campaign_viewed", {"isolated": True}, milestone_key(str(user.id), "demo_campaign_viewed"))
    return demo_payload()


def reject_demo_action(action: str) -> None:
    try:
        assert_demo_action_allowed(action)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def note_campaign_created(db: Session, user_id) -> None:
    count = db.query(Campaign).filter(Campaign.user_id == user_id).count()
    if count >= 1:
        record_event(db, user_id, "first_campaign_created", {"campaign_count": count}, milestone_key(str(user_id), "first_campaign_created"))


def note_campaign_launched(db: Session, user_id) -> None:
    record_event(db, user_id, "first_campaign_launched", {}, milestone_key(str(user_id), "first_campaign_launched"))


def note_email_generated(db: Session, user_id) -> None:
    record_event(db, user_id, "first_email_generated", {}, milestone_key(str(user_id), "first_email_generated"))


def note_mailbox_connected(db: Session, user_id) -> None:
    record_event(db, user_id, "mailbox_connected", {}, milestone_key(str(user_id), "mailbox_connected"))


def suggest_icp(description: str) -> Dict[str, Any]:
    return suggest_filters_from_description(description)


def _sync_milestones(db: Session, user_id, signals: Dict[str, Any]) -> None:
    mapping = (
        ("first_campaign_created", signals.get("campaign_count", 0) > 0),
        ("first_leads_discovered", signals.get("lead_count", 0) > 0),
        ("first_research_completed", signals.get("researched_lead_count", 0) > 0),
        ("first_email_generated", bool(signals.get("email_ready"))),
        ("mailbox_connected", bool(signals.get("mailbox_connected"))),
        ("first_preflight_completed", bool(signals.get("preflight_ready"))),
        ("first_campaign_launched", bool(signals.get("campaign_launched"))),
    )
    for name, happened in mapping:
        if happened:
            record_event(db, user_id, name, {}, milestone_key(str(user_id), name))


def _user_has_activity(db: Session, user_id) -> bool:
    if db.query(Campaign.id).filter(Campaign.user_id == user_id).first():
        return True
    if db.query(Lead.id).filter(Lead.org_id == user_id).first():
        return True
    if db.query(EmailProviderSettings.id).filter(EmailProviderSettings.user_id == user_id).first():
        return True
    return False


def _owned_guided(db: Session, user: User, guided_id: UUID) -> GuidedCampaignState:
    state = db.query(GuidedCampaignState).filter(
        GuidedCampaignState.id == guided_id,
        GuidedCampaignState.user_id == user.id,
    ).first()
    if not state:
        raise HTTPException(status_code=404, detail="Guided campaign not found.")
    return state


def _owned_campaign(db: Session, user: User, campaign_id) -> Campaign:
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id, Campaign.user_id == user.id).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return campaign


def serialize_guided(db: Session, user: User, state: GuidedCampaignState) -> Dict[str, Any]:
    campaign = _owned_campaign(db, user, state.campaign_id)
    return {
        "id": str(state.id),
        "campaign_id": str(campaign.id),
        "campaign_name": campaign.name,
        "campaign_status": campaign.status.value if hasattr(campaign.status, "value") else str(campaign.status),
        "stage": state.stage,
        "payload": state.payload or {},
        "updated_at": _iso(state.updated_at),
    }


def _analysis_response(record: WebsiteAnalysisRecord) -> Dict[str, Any]:
    return {
        "id": str(record.id),
        "url": record.url,
        "status": record.status,
        "result": record.result,
        "error": record.error,
        "created_at": _iso(record.created_at),
        "completed_at": _iso(record.completed_at),
    }


def _default_campaign_name(profile: Dict[str, Any]) -> str:
    company = profile.get("company_name") or "My"
    return f"{company} first campaign"


def _campaign_description(payload: Dict[str, Any], profile: Dict[str, Any]) -> str:
    lines = []
    offering = payload.get("offering") or profile.get("value_proposition") or profile.get("business_description")
    audience = payload.get("target_audience") or profile.get("ideal_customer_description")
    objective = payload.get("objective")
    if offering:
        lines.append(f"Offer: {offering}")
    if audience:
        lines.append(f"Target audience: {audience}")
    if objective:
        lines.append(f"Objective: {objective}")
    return "\n".join(lines) or "Draft campaign created from the guided setup."


def _guided_payload(payload: Dict[str, Any], profile: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "offering": payload.get("offering") or profile.get("value_proposition") or "",
        "objective": payload.get("objective") or "",
        "target_audience": payload.get("target_audience") or profile.get("ideal_customer_description") or "",
        "target_locations": payload.get("target_locations") or profile.get("target_locations") or [],
        "target_industries": payload.get("target_industries") or profile.get("target_industries") or [],
        "target_job_titles": payload.get("target_job_titles") or profile.get("target_job_titles") or [],
        "target_company_sizes": payload.get("target_company_sizes") or profile.get("target_company_sizes") or [],
        "requested_lead_quantity": payload.get("requested_lead_quantity") or 25,
        "discovery_job_id": None,
        "selected_lead_ids": [],
    }


def _starter_body(offering: str) -> str:
    relevance = offering.strip() if offering else "there may be a relevant fit"
    return (
        "Hi {{first_name}},\n\n"
        f"I am reaching out because {relevance} may matter for {{company}}.\n\n"
        "Would you be open to a short conversation?\n\n"
        "Best,\n"
        "{{sender_name}}"
    )


def _iso(value):
    return value.isoformat() if value else None
