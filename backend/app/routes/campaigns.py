"""Campaign management routes."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session
from typing import List, Annotated
from uuid import UUID
from pydantic import BaseModel

from app.database import get_db
from app.models.user import User
from app.models.campaign import Campaign, CampaignStatus
from app.models.sequence_step import SequenceStep
from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
from app.models.lead import Lead
from app.models.lead_score import LeadScore
from app.models.email_provider import EmailProviderSettings, ProviderType
from app.schemas.campaign import (
    CampaignCreate,
    CampaignUpdate,
    CampaignResponse,
    CampaignWithSteps,
    CampaignPreflightResponse,
    GenerateSequenceRequest,
    GenerateSequenceResponse,
    SequenceStepResponse
)
from app.services.auth import get_current_user
from app.services.rate_limiter import enforce_rate_limit
from app.services.sequence_generation_agent import generate_sequence
from app.services.campaign_preflight import evaluate_campaign_preflight
from app.services.campaign_guard import sent_today_count, strict_safe_mode_daily_cap
from app.services.spam_check_service import get_user_sending_behavior

router = APIRouter()
logger = __import__("logging").getLogger(__name__)


def _note_onboarding(function_name: str, db: Session, user_id) -> None:
    """Record an activation event without affecting campaign behavior if it fails."""
    try:
        from app.services import onboarding_service

        getattr(onboarding_service, function_name)(db, user_id)
    except Exception:
        logger.warning("Onboarding event %s was not recorded", function_name, exc_info=True)


class EnqueueLeadsRequest(BaseModel):
    """Request to enqueue leads to a campaign."""
    lead_ids: List[str]


def _campaign_preflight(db: Session, campaign: Campaign, current_user: User) -> dict:
    steps = db.query(SequenceStep).filter(
        SequenceStep.campaign_id == campaign.id
    ).order_by(SequenceStep.step_index).all()

    enrolled_leads = db.query(CampaignLead, Lead).join(
        Lead, CampaignLead.lead_id == Lead.id
    ).filter(
        CampaignLead.campaign_id == campaign.id,
        Lead.org_id == current_user.id,
    ).all()

    lead_score_eligibilities = {}
    if enrolled_leads:
        lead_ids = [lead.id for _, lead in enrolled_leads]
        score_rows = db.query(LeadScore.contact_id, LeadScore.send_eligibility).filter(
            LeadScore.contact_id.in_(lead_ids)
        ).order_by(LeadScore.updated_at.desc()).all()
        for contact_id, eligibility in score_rows:
            lead_score_eligibilities.setdefault(contact_id, eligibility)

    mailbox = db.query(EmailProviderSettings).filter(
        EmailProviderSettings.user_id == current_user.id
    ).first()
    if mailbox and mailbox.provider_type == ProviderType.SMTP:
        has_mailbox = bool(
            mailbox.from_name
            and mailbox.from_email
            and mailbox.smtp_host
            and mailbox.smtp_port
            and mailbox.smtp_username
            and mailbox.smtp_password_encrypted
        )
    elif mailbox and mailbox.provider_type == ProviderType.SENDGRID:
        has_mailbox = bool(
            mailbox.from_name
            and mailbox.from_email
            and mailbox.sendgrid_api_key_encrypted
        )
    else:
        has_mailbox = False
    sending_behavior = get_user_sending_behavior(db, current_user.id)
    daily_limit = strict_safe_mode_daily_cap(db, current_user.id)

    result = evaluate_campaign_preflight(
        campaign_id=campaign.id,
        steps=steps,
        enrolled_leads=enrolled_leads,
        has_mailbox=has_mailbox,
        sending_behavior=sending_behavior,
        sent_today=sent_today_count(db, current_user.id),
        daily_limit=daily_limit,
        lead_score_eligibilities=lead_score_eligibilities,
    )
    from app.services.onboarding_logic import content_readiness_findings, merge_preflight

    extra = content_readiness_findings(
        str(campaign.id),
        steps,
        [lead for _, lead in enrolled_leads],
    )
    return merge_preflight(result, extra)


def _require_campaign_preflight_ready(db: Session, campaign: Campaign, current_user: User) -> None:
    preflight = _campaign_preflight(db, campaign, current_user)
    blockers = [
        finding["message"]
        for finding in preflight["findings"]
        if finding["severity"] == "blocker"
    ]
    if blockers:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Campaign preflight found critical blockers. Resolve them before activating.",
                "blockers": blockers,
                "preflight": preflight,
            },
        )


@router.get("/campaigns", response_model=List[CampaignResponse])
async def list_campaigns(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    List all campaigns for the current user.
    
    Args:
        current_user: Authenticated user
        db: Database session
        
    Returns:
        List of campaigns
    """
    campaigns = db.query(Campaign).filter(
        Campaign.user_id == current_user.id
    ).order_by(Campaign.created_at.desc()).all()

    if campaigns:
        step_counts = dict(
            db.query(SequenceStep.campaign_id, func.count(SequenceStep.id))
            .filter(SequenceStep.campaign_id.in_([campaign.id for campaign in campaigns]))
            .group_by(SequenceStep.campaign_id)
            .all()
        )
        for campaign in campaigns:
            campaign.steps_count = step_counts.get(campaign.id, 0)

    return campaigns


@router.get(
    "/campaigns/{campaign_id}/preflight",
    response_model=CampaignPreflightResponse,
)
async def get_campaign_preflight(
    campaign_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return read-only readiness checks for a campaign owned by the user."""
    campaign = db.query(Campaign).filter(
        Campaign.id == campaign_id,
        Campaign.user_id == current_user.id,
    ).first()

    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    return _campaign_preflight(db, campaign, current_user)


@router.post("/campaigns", response_model=CampaignResponse)
async def create_campaign(
    campaign: CampaignCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Create a new campaign.
    
    Args:
        campaign: Campaign data
        current_user: Authenticated user
        db: Database session
        
    Returns:
        Created campaign
    """
    db_campaign = Campaign(
        user_id=current_user.id,
        name=campaign.name,
        description=campaign.description,
        status=CampaignStatus.DRAFT
    )
    
    db.add(db_campaign)
    db.commit()
    db.refresh(db_campaign)
    _note_onboarding("note_campaign_created", db, current_user.id)

    return db_campaign


@router.post("/campaigns/generate-sequence", response_model=GenerateSequenceResponse)
async def generate_campaign_sequence(
    request: GenerateSequenceRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Generate an AI sequence and create a new campaign.
    """
    enforce_rate_limit("ai_generate", str(current_user.id))

    # Create campaign
    db_campaign = Campaign(
        user_id=current_user.id,
        name=request.campaign_name,
        description=f"AI Generated Sequence for {request.product_name}",
        status=CampaignStatus.DRAFT,
    )
    
    db.add(db_campaign)
    db.commit()
    db.refresh(db_campaign)

    steps_created = []

    try:
        generated_steps = await generate_sequence(
            product_name=request.product_name,
            product_description=request.product_description,
            target_audience=request.target_audience,
            campaign_goal=request.campaign_goal,
            tone=request.tone,
            number_of_steps=request.number_of_steps
        )
        
        for g_step in generated_steps:
            db_step = SequenceStep(
                campaign_id=db_campaign.id,
                step_index=g_step.step,
                delay_days=0 if g_step.step == 1 else 3,
                subject_template=g_step.subject,
                body_template=g_step.body,
                use_ai_generation=False, # We used AI to build the campaign, but not per-lead personalized here unless chosen later
                is_ai_generated=True,
                ai_goal=g_step.purpose
            )
            db.add(db_step)
            steps_created.append(db_step)
            
        db.commit()
        for step in steps_created:
            db.refresh(step)

    except Exception as exc:
        import logging
        logger = logging.getLogger(__name__)
        logger.exception("Failed to generate AI sequence for campaign %s", db_campaign.id)
        db.rollback()
        persisted_campaign = db.query(Campaign).filter(Campaign.id == db_campaign.id).first()
        if persisted_campaign:
            db.delete(persisted_campaign)
            db.commit()
        raise HTTPException(
            status_code=502,
            detail="AI sequence generation failed. No campaign was created. Retry or create a draft campaign and add steps manually.",
        ) from exc

    return GenerateSequenceResponse(
        campaign_id=db_campaign.id,
        campaign_name=db_campaign.name,
        steps=[SequenceStepResponse.from_orm(step) for step in steps_created]
    )



@router.get("/campaigns/{campaign_id}", response_model=CampaignWithSteps)
async def get_campaign(
    campaign_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get a campaign with its sequence steps.
    
    Args:
        campaign_id: Campaign ID
        current_user: Authenticated user
        db: Database session
        
    Returns:
        Campaign with steps
    """
    campaign = db.query(Campaign).filter(
        Campaign.id == campaign_id,
        Campaign.user_id == current_user.id
    ).first()
    
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    
    # Get sequence steps
    steps = db.query(SequenceStep).filter(
        SequenceStep.campaign_id == campaign_id
    ).order_by(SequenceStep.step_index).all()
    
    return CampaignWithSteps(
        id=campaign.id,
        user_id=campaign.user_id,
        name=campaign.name,
        description=campaign.description,
        status=campaign.status.value,
        steps_count=len(steps),
        created_at=campaign.created_at,
        updated_at=campaign.updated_at,
        steps=steps
    )


@router.put("/campaigns/{campaign_id}", response_model=CampaignResponse)
async def update_campaign(
    campaign_id: UUID,
    campaign_update: CampaignUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Update a campaign.
    
    Args:
        campaign_id: Campaign ID
        campaign_update: Updated campaign data
        current_user: Authenticated user
        db: Database session
        
    Returns:
        Updated campaign
    """
    campaign = db.query(Campaign).filter(
        Campaign.id == campaign_id,
        Campaign.user_id == current_user.id
    ).first()
    
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    
    # Update fields
    if campaign_update.name is not None:
        campaign.name = campaign_update.name
    if campaign_update.description is not None:
        campaign.description = campaign_update.description
    if campaign_update.status is not None:
        try:
            requested_status = CampaignStatus(campaign_update.status)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid campaign status") from exc
        if requested_status == CampaignStatus.ACTIVE and campaign.status != CampaignStatus.ACTIVE:
            _require_campaign_preflight_ready(db, campaign, current_user)
        campaign.status = requested_status
    
    db.commit()
    db.refresh(campaign)
    
    return campaign


@router.delete("/campaigns/{campaign_id}")
async def delete_campaign(
    campaign_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Delete a campaign.
    
    Args:
        campaign_id: Campaign ID
        current_user: Authenticated user
        db: Database session
        
    Returns:
        Success message
    """
    campaign = db.query(Campaign).filter(
        Campaign.id == campaign_id,
        Campaign.user_id == current_user.id
    ).first()
    
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    
    db.delete(campaign)
    db.commit()
    
    return {"message": "Campaign deleted successfully"}


@router.post("/{campaign_id}/enqueue")
async def enqueue_leads_to_campaign(
    campaign_id: str,
    request: EnqueueLeadsRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
    Enqueue multiple leads to a campaign sequence.
    
    Creates CampaignLead records for each lead and queues the first
    sequence step to be sent immediately via Celery worker.
    
    Args:
        campaign_id: Campaign ID
        request: Payload containing list of lead_ids
        current_user: Authenticated user
        db: Database session
        
    Returns:
        Success message with count of enqueued leads
    """
    enforce_rate_limit("campaign_send", str(current_user.id))

    # Verify campaign exists and belongs to user
    campaign = db.query(Campaign).filter(
        Campaign.id == campaign_id,
        Campaign.user_id == current_user.id
    ).first()
    
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    
    # Verify campaign has at least one sequence step
    step_count = db.query(SequenceStep).filter(
        SequenceStep.campaign_id == campaign_id
    ).count()
    
    if step_count == 0:
        raise HTTPException(
            status_code=400,
            detail="Campaign has no sequence steps configured"
        )
    
    # Verify all leads exist and belong to user
    leads = db.query(Lead).filter(
        Lead.id.in_(request.lead_ids),
        Lead.org_id == current_user.id
    ).all()
    
    if len(leads) != len(request.lead_ids):
        raise HTTPException(
            status_code=400,
            detail="One or more lead IDs are invalid or do not belong to you"
        )
        
    # Enforce Sprint 3 Send Eligibility Rules
    from app.models.lead_score import SendEligibility
    invalid_leads = [
        lead.email for lead in leads 
        if lead.send_eligibility != SendEligibility.SENDABLE.value
    ]
    if invalid_leads:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot enqueue leads that are not SENDABLE: {', '.join(invalid_leads)}"
        )
    
    enqueued_count = 0
    from datetime import datetime
    
    for lead_id in request.lead_ids:
        # Check if lead is already in this campaign
        existing = db.query(CampaignLead).filter(
            CampaignLead.campaign_id == campaign_id,
            CampaignLead.lead_id == lead_id
        ).first()
        
        if existing:
            # Skip if already enrolled
            continue
        
        # Create CampaignLead record with next_run_at set to now
        campaign_lead = CampaignLead(
            campaign_id=campaign_id,
            lead_id=lead_id,
            status=CampaignLeadStatus.PENDING.value,
            current_step_index=0,
            last_step_index=0,
            next_run_at=datetime.utcnow()  # Set to trigger immediately
        )
        db.add(campaign_lead)
        
        enqueued_count += 1
    
    db.commit()
    
    return {
        "message": f"Successfully enqueued {enqueued_count} lead(s) to campaign",
        "enqueued_count": enqueued_count,
        "skipped_count": len(request.lead_ids) - enqueued_count
    }


@router.post("/{campaign_id}/activate")
async def activate_campaign(
    campaign_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
    Activate a campaign and trigger sending for all enrolled leads.
    
    Args:
        campaign_id: Campaign ID
        current_user: Authenticated user
        db: Database session
        
    Returns:
        Success message
    """
    from datetime import datetime
    
    # Verify campaign exists and belongs to user
    campaign = db.query(Campaign).filter(
        Campaign.id == campaign_id,
        Campaign.user_id == current_user.id
    ).first()
    
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    _require_campaign_preflight_ready(db, campaign, current_user)

    # Update campaign status
    campaign.status = CampaignStatus.ACTIVE
    
    # Set next_run_at for all pending/in_progress leads to now
    now = datetime.utcnow()
    db.query(CampaignLead).filter(
        CampaignLead.campaign_id == campaign_id,
        CampaignLead.status.in_([
            CampaignLeadStatus.PENDING.value,
            CampaignLeadStatus.IN_PROGRESS.value
        ])
    ).update({
        "next_run_at": now
    }, synchronize_session=False)
    
    db.commit()
    _note_onboarding("note_campaign_launched", db, current_user.id)

    return {"message": "Campaign activated successfully"}


@router.post("/{campaign_id}/pause")
async def pause_campaign(
    campaign_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)]
):
    """
    Pause a campaign.
    
    Args:
        campaign_id: Campaign ID
        current_user: Authenticated user
        db: Database session
        
    Returns:
        Success message
    """
    # Verify campaign exists and belongs to user
    campaign = db.query(Campaign).filter(
        Campaign.id == campaign_id,
        Campaign.user_id == current_user.id
    ).first()
    
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    
    # Update campaign status
    campaign.status = CampaignStatus.PAUSED
    db.commit()
    
    return {"message": "Campaign paused successfully"}


@router.get("/campaigns/{campaign_id}/leads")
async def get_campaign_leads(
    campaign_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get all enrolled leads for a campaign.
    
    Args:
        campaign_id: Campaign ID
        current_user: Authenticated user
        db: Database session
        
    Returns:
        List of enrolled leads with their campaign status
    """
    # Verify campaign exists and belongs to user
    campaign = db.query(Campaign).filter(
        Campaign.id == campaign_id,
        Campaign.user_id == current_user.id
    ).first()
    
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    
    # Get campaign leads with lead details
    campaign_leads = db.query(CampaignLead, Lead).join(
        Lead, CampaignLead.lead_id == Lead.id
    ).filter(
        CampaignLead.campaign_id == campaign_id
    ).order_by(CampaignLead.created_at.desc()).all()
    
    result = []
    for campaign_lead, lead in campaign_leads:
        result.append({
            "id": str(campaign_lead.id),
            "lead_id": str(lead.id),
            "email": lead.email,
            "first_name": lead.first_name,
            "last_name": lead.last_name,
            "company": lead.company,
            "title": lead.title,
            "status": campaign_lead.status,
            "current_step_index": campaign_lead.current_step_index,
            "last_step_index": campaign_lead.last_step_index,
            "next_run_at": campaign_lead.next_run_at.isoformat() if campaign_lead.next_run_at else None,
            "last_sent_at": campaign_lead.last_sent_at.isoformat() if campaign_lead.last_sent_at else None,
            "created_at": campaign_lead.created_at.isoformat() if campaign_lead.created_at else None
        })
    
    return result


@router.post("/campaigns/test-send")
async def test_send(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Test endpoint for QA testing - simulates sending an email.
    Checks quota limits and returns appropriate response.
    
    For QA testing of warm-up limits and throttling.
    """
    from datetime import date, datetime
    from ..models.sending_log import SendingLog
    from ..models.email_warmup_domain import EmailWarmupDomain
    
    recipient = payload.get("to")
    if not recipient:
        raise HTTPException(status_code=400, detail="Recipient email required")
    
    # Check today's quota
    today = date.today()
    sent_today = db.query(SendingLog).filter(
        SendingLog.user_id == current_user.id,
        SendingLog.created_at >= datetime.combine(today, datetime.min.time()),
        SendingLog.status == "sent"
    ).count()
    
    # Get warmup limit
    warmup_domain = db.query(EmailWarmupDomain).filter(
        EmailWarmupDomain.org_id == current_user.id
    ).first()
    
    daily_limit = warmup_domain.daily_limit if warmup_domain else 50
    
    # Check if over limit
    if sent_today >= daily_limit:
        raise HTTPException(
            status_code=429,
            detail={
                "error": "Daily sending limit reached",
                "limit": daily_limit,
                "sent_today": sent_today,
                "reset_at": "midnight UTC"
            }
        )
    
    # Log the "send" (for testing, we don't actually send)
    log = SendingLog(
        user_id=current_user.id,
        lead_id=None,
        to_email=recipient,
        subject=payload.get("subject", "Test Email"),
        provider_type="test",
        status="sent"
    )
    db.add(log)
    db.commit()
    
    remaining = daily_limit - (sent_today + 1)
    
    return {
        "status": "sent",
        "message": "Test email logged successfully",
        "recipient": recipient,
        "quota_remaining": remaining,
        "sent_today": sent_today + 1,
        "daily_limit": daily_limit
    }
