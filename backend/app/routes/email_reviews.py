"""Authenticated, tenant-isolated routes for reviewing AI-generated campaign emails."""
from datetime import datetime
from typing import List, Optional
from uuid import UUID
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.campaign import Campaign, CampaignStatus
from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
from app.models.email_review_draft import EmailReviewDraft, EmailReviewStatus
from app.models.lead import Lead
from app.models.user import User
from app.schemas.email import EmailReviewDraftResponse
from app.services.auth import get_current_user
from app.workers.email_worker import send_email_task

router = APIRouter(prefix="/email-reviews", tags=["email_reviews"])
logger = logging.getLogger(__name__)


@router.get("", response_model=List[EmailReviewDraftResponse])
def list_email_reviews(
    status: Optional[str] = Query(default=EmailReviewStatus.PENDING.value),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List AI email review drafts scoped to the authenticated organization."""
    query = db.query(EmailReviewDraft).filter(
        EmailReviewDraft.org_id == current_user.id
    )
    if status and status.lower() != "all":
        valid_statuses = {s.value for s in EmailReviewStatus}
        if status not in valid_statuses:
            raise HTTPException(status_code=400, detail="Invalid review status filter")
        query = query.filter(EmailReviewDraft.status == status)

    return query.order_by(EmailReviewDraft.created_at.desc()).all()


@router.get("/{draft_id}", response_model=EmailReviewDraftResponse)
def get_email_review(
    draft_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve a single AI email review draft scoped to the authenticated organization."""
    draft = (
        db.query(EmailReviewDraft)
        .filter(
            EmailReviewDraft.id == draft_id,
            EmailReviewDraft.org_id == current_user.id,
        )
        .first()
    )
    if not draft:
        raise HTTPException(status_code=404, detail="Review draft not found")
    return draft


@router.post("/{draft_id}/approve", response_model=EmailReviewDraftResponse)
def approve_email_review(
    draft_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Approve a pending AI email draft and enqueue it for sending."""
    now = datetime.utcnow()
    draft_ref = (
        db.query(EmailReviewDraft)
        .filter(
            EmailReviewDraft.id == draft_id,
            EmailReviewDraft.org_id == current_user.id,
        )
        .first()
    )
    if not draft_ref:
        raise HTTPException(status_code=404, detail="Review draft not found")

    # Acquire row locks in canonical order (Lead -> CampaignLead -> Campaign ->
    # EmailReviewDraft) to match _validate_campaign_send() and prevent deadlocks.
    lead = (
        db.query(Lead)
        .filter(
            Lead.id == draft_ref.lead_id,
            Lead.org_id == current_user.id,
        )
        .with_for_update()
        .first()
    )
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    campaign_lead = (
        db.query(CampaignLead)
        .filter(
            CampaignLead.id == draft_ref.campaign_lead_id,
            CampaignLead.campaign_id == draft_ref.campaign_id,
            CampaignLead.lead_id == lead.id,
        )
        .with_for_update()
        .first()
    )
    if not campaign_lead:
        raise HTTPException(status_code=404, detail="Campaign enrollment not found")

    campaign = (
        db.query(Campaign)
        .filter(
            Campaign.id == draft_ref.campaign_id,
            Campaign.user_id == current_user.id,
        )
        .with_for_update()
        .first()
    )
    if not campaign or campaign.status != CampaignStatus.ACTIVE:
        raise HTTPException(status_code=409, detail="Campaign is not active")

    draft = (
        db.query(EmailReviewDraft)
        .filter(
            EmailReviewDraft.id == draft_id,
            EmailReviewDraft.org_id == current_user.id,
        )
        .with_for_update()
        .first()
    )
    if not draft:
        raise HTTPException(status_code=404, detail="Review draft not found")
    if draft.status != EmailReviewStatus.PENDING.value:
        raise HTTPException(status_code=409, detail="Draft has already been reviewed")

    if lead.do_not_contact or lead.is_do_not_contact or lead.unsubscribed_at is not None:
        raise HTTPException(status_code=409, detail="Lead is suppressed from sending")

    if (
        campaign_lead.replied_at is not None
        or campaign_lead.status in (
            CampaignLeadStatus.STOPPED.value,
            CampaignLeadStatus.COMPLETED.value,
        )
    ):
        raise HTTPException(status_code=409, detail="Campaign enrollment is no longer active")

    updated_drafts = (
        db.query(EmailReviewDraft)
        .filter(
            EmailReviewDraft.id == draft.id,
            EmailReviewDraft.org_id == current_user.id,
            EmailReviewDraft.status == EmailReviewStatus.PENDING.value,
        )
        .update(
            {
                EmailReviewDraft.status: EmailReviewStatus.APPROVED.value,
                EmailReviewDraft.reviewed_by: current_user.id,
                EmailReviewDraft.reviewed_at: now,
                EmailReviewDraft.updated_at: now,
            },
            synchronize_session=False,
        )
    )
    if updated_drafts != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Draft has already been reviewed")

    campaign_lead.status = CampaignLeadStatus.PROCESSING.value
    campaign_lead.current_step_index = draft.step_index
    campaign_lead.next_run_at = now
    campaign_lead.updated_at = now
    db.commit()
    db.refresh(draft)

    try:
        send_email_task.delay(
            user_id=str(current_user.id),
            to_email=lead.email,
            subject=draft.subject,
            body=draft.body,
            lead_id=str(draft.lead_id),
            campaign_id=str(draft.campaign_id),
            step_index=draft.step_index,
            campaign_lead_id=str(draft.campaign_lead_id),
            in_reply_to=draft.in_reply_to,
            references=draft.references,
        )
    except Exception as exc:
        logger.warning(
            "Broker enqueue failed after approving draft %s; marking campaign_lead %s QUEUED for reconciliation: %s",
            draft.id,
            draft.campaign_lead_id,
            exc,
        )
        db.query(CampaignLead).filter(
            CampaignLead.id == draft.campaign_lead_id,
            CampaignLead.status == CampaignLeadStatus.PROCESSING.value,
        ).update(
            {
                CampaignLead.status: CampaignLeadStatus.QUEUED.value,
                CampaignLead.next_run_at: now,
                CampaignLead.updated_at: datetime.utcnow(),
            },
            synchronize_session=False,
        )
        db.commit()
    logger.info("Approved email review draft %s for campaign_lead %s", draft.id, draft.campaign_lead_id)
    return draft


@router.post("/{draft_id}/reject", response_model=EmailReviewDraftResponse)
def reject_email_review(
    draft_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Reject a pending AI email draft and stop automatic sending for that enrollment."""
    now = datetime.utcnow()

    # Read draft references first without acquiring a row lock.
    draft_ref = (
        db.query(EmailReviewDraft)
        .filter(
            EmailReviewDraft.id == draft_id,
            EmailReviewDraft.org_id == current_user.id,
        )
        .first()
    )
    if not draft_ref:
        raise HTTPException(status_code=404, detail="Review draft not found")

    # Maintain the same lock order as approval and campaign sending:
    # Lead -> CampaignLead -> Campaign -> EmailReviewDraft.
    lead = (
        db.query(Lead)
        .filter(
            Lead.id == draft_ref.lead_id,
            Lead.org_id == current_user.id,
        )
        .with_for_update()
        .first()
    )
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    campaign_lead = (
        db.query(CampaignLead)
        .filter(
            CampaignLead.id == draft_ref.campaign_lead_id,
            CampaignLead.campaign_id == draft_ref.campaign_id,
            CampaignLead.lead_id == lead.id,
        )
        .with_for_update()
        .first()
    )
    if not campaign_lead:
        raise HTTPException(
            status_code=404,
            detail="Campaign enrollment not found",
        )

    campaign = (
        db.query(Campaign)
        .filter(
            Campaign.id == draft_ref.campaign_id,
            Campaign.user_id == current_user.id,
        )
        .with_for_update()
        .first()
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    draft = (
        db.query(EmailReviewDraft)
        .filter(
            EmailReviewDraft.id == draft_id,
            EmailReviewDraft.org_id == current_user.id,
        )
        .with_for_update()
        .first()
    )
    if not draft:
        raise HTTPException(status_code=404, detail="Review draft not found")

    if draft.status != EmailReviewStatus.PENDING.value:
        raise HTTPException(
            status_code=409,
            detail="Draft has already been reviewed",
        )

    draft.status = EmailReviewStatus.REJECTED.value
    draft.reviewed_by = current_user.id
    draft.reviewed_at = now
    draft.updated_at = now

    if campaign_lead.status != CampaignLeadStatus.COMPLETED.value:
        campaign_lead.status = CampaignLeadStatus.STOPPED.value
        campaign_lead.stop_reason = "email_review_rejected"
        campaign_lead.next_run_at = None
        campaign_lead.updated_at = now

    db.commit()
    db.refresh(draft)

    logger.info(
        "Rejected email review draft %s for campaign_lead %s",
        draft.id,
        draft.campaign_lead_id,
    )
    return draft