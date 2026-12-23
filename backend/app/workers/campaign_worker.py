"""Celery tasks for campaign execution."""
from typing import Optional
from uuid import UUID
from datetime import datetime, timedelta
import asyncio
import re
from sqlalchemy import and_, or_
from app.celery_app import celery_app
from app.database import SessionLocal
from app.models.campaign import Campaign, CampaignStatus
from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
from app.models.sequence_step import SequenceStep
from app.models.lead import Lead
from sqlalchemy.exc import IntegrityError
from app.models.email_review_draft import EmailReviewDraft, EmailReviewStatus
from app.models.sending_log import SendingLog, SendStatus
from app.workers.email_worker import CAMPAIGN_SEND_LEASE, send_email_task
from app.services.ai_email_service import generate_email, generate_followup_email
from app.services.lead_research_service import research_lead_with_status
from app.services.audit_logger import AuditLogger
from app.services.campaign_guard import enforce_campaign_send_limit
from app.services.spam_check_service import (
    analyze_email,
    can_send_email,
    enforce_behavior_safety,
    get_user_domain_authentication,
    get_user_sending_behavior,
)
import logging

logger = logging.getLogger(__name__)

APPROVED_DISPATCH_LEASE = timedelta(minutes=15)


def reconcile_approved_email_drafts(db=None) -> int:
    """Re-enqueue approved AI email drafts that have not yet been claimed/sent."""
    own_session = db is None
    if own_session:
        db = SessionLocal()
    dispatched = 0
    try:
        now = datetime.utcnow()
        pairs_query = (
            db.query(EmailReviewDraft, CampaignLead, Campaign, Lead)
            .join(CampaignLead, CampaignLead.id == EmailReviewDraft.campaign_lead_id)
            .join(Campaign, Campaign.id == EmailReviewDraft.campaign_id)
            .join(Lead, Lead.id == EmailReviewDraft.lead_id)
            .filter(
                EmailReviewDraft.status == EmailReviewStatus.APPROVED.value,
                Campaign.status == CampaignStatus.ACTIVE,
                Campaign.user_id == EmailReviewDraft.org_id,
                Lead.org_id == EmailReviewDraft.org_id,
                CampaignLead.replied_at.is_(None),
                CampaignLead.last_step_index == EmailReviewDraft.step_index - 1,
                or_(
                    CampaignLead.status == CampaignLeadStatus.QUEUED.value,
                    and_(
                        CampaignLead.status == CampaignLeadStatus.PENDING.value,
                        CampaignLead.next_run_at.isnot(None),
                        CampaignLead.next_run_at <= now,
                    ),
                    and_(
                        CampaignLead.status == CampaignLeadStatus.PROCESSING.value,
                        CampaignLead.updated_at <= now - APPROVED_DISPATCH_LEASE,
                    ),
                ),
            )
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            pairs_query = pairs_query.with_for_update(skip_locked=True, of=CampaignLead)
        approved_pairs = pairs_query.all()
        for draft, cl, campaign, lead in approved_pairs:
            if lead.do_not_contact or lead.is_do_not_contact or lead.unsubscribed_at is not None:
                stop_reason = (
                    "unsubscribed"
                    if lead.unsubscribed_at is not None
                    else "do_not_contact"
                )
                stop_time = datetime.utcnow()
                stopped_rows = (
                    db.query(CampaignLead)
                    .filter(
                        CampaignLead.id == cl.id,
                        CampaignLead.status == cl.status,
                        CampaignLead.updated_at == cl.updated_at,
                        CampaignLead.replied_at.is_(None),
                        CampaignLead.last_step_index == draft.step_index - 1,
                    )
                    .update(
                        {
                            CampaignLead.status: CampaignLeadStatus.STOPPED.value,
                            CampaignLead.stop_reason: cl.stop_reason or stop_reason,
                            CampaignLead.next_run_at: None,
                            CampaignLead.updated_at: stop_time,
                        },
                        synchronize_session=False,
                    )
                )
                if stopped_rows == 1:
                    db.commit()
                else:
                    db.rollback()
                continue
            existing_log = (
                db.query(SendingLog)
                .filter(
                    SendingLog.campaign_lead_id == cl.id,
                    SendingLog.step_index == draft.step_index,
                    or_(
                        SendingLog.status.in_([
                            SendStatus.SENDING,
                            SendStatus.SENT,
                            SendStatus.AMBIGUOUS,
                        ]),
                        and_(
                            SendingLog.status == SendStatus.CLAIMED,
                            SendingLog.created_at.isnot(None),
                            SendingLog.created_at > now - CAMPAIGN_SEND_LEASE,
                        ),
                    ),
                )
                .first()
            )
            if existing_log:
                continue

            prev_status = cl.status
            prev_updated_at = cl.updated_at
            claim_time = datetime.utcnow()
            claimed = (
                db.query(CampaignLead)
                .filter(
                    CampaignLead.id == cl.id,
                    CampaignLead.status == prev_status,
                    CampaignLead.updated_at == prev_updated_at,
                    CampaignLead.replied_at.is_(None),
                    CampaignLead.last_step_index == draft.step_index - 1,
                )
                .update(
                    {
                        CampaignLead.status: CampaignLeadStatus.PROCESSING.value,
                        CampaignLead.current_step_index: draft.step_index,
                        CampaignLead.next_run_at: claim_time,
                        CampaignLead.updated_at: claim_time,
                    },
                    synchronize_session=False,
                )
            )
            if claimed != 1:
                db.rollback()
                continue
            db.commit()

            try:
                send_email_task.delay(
                    user_id=str(draft.org_id),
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
                dispatched += 1
            except Exception as exc:
                logger.warning(
                    "Approved draft %s reconciliation enqueue failed (restoring QUEUED): %s",
                    draft.id,
                    exc,
                )
                db.query(CampaignLead).filter(
                    CampaignLead.id == cl.id,
                    CampaignLead.status == CampaignLeadStatus.PROCESSING.value,
                    CampaignLead.updated_at == claim_time,
                ).update(
                    {
                        CampaignLead.status: CampaignLeadStatus.QUEUED.value,
                        CampaignLead.next_run_at: claim_time,
                        CampaignLead.updated_at: datetime.utcnow(),
                    },
                    synchronize_session=False,
                )
                db.commit()
        return dispatched
    finally:
        if own_session:
            db.close()


@celery_app.task(name="check_pending_campaigns")
def check_pending_campaigns():
    """
    Periodic task to check for campaign leads that need to be processed.
    This runs every minute via Celery Beat.
    """
    db = SessionLocal()
    
    try:
        reconcile_approved_email_drafts(db=db)
        now = datetime.utcnow()

        # A processing row is reclaimed only after the worker's hard time limit
        # plus a recovery buffer; its due timestamp remains untouched.
        pending_leads = (
            db.query(CampaignLead)
            .join(Campaign, Campaign.id == CampaignLead.campaign_id)
            .filter(
                Campaign.status == CampaignStatus.ACTIVE,
                or_(
                    CampaignLead.status.in_([
                        CampaignLeadStatus.PENDING.value,
                        CampaignLeadStatus.IN_PROGRESS.value,
                        CampaignLeadStatus.QUEUED.value,
                    ]),
                    and_(
                        CampaignLead.status == CampaignLeadStatus.PROCESSING.value,
                        CampaignLead.updated_at <= now - timedelta(minutes=31),
                    ),
                ),
                CampaignLead.replied_at.is_(None),
                CampaignLead.next_run_at.isnot(None),
                CampaignLead.next_run_at <= now,
            )
            .all()
        )

        print(f"Found {len(pending_leads)} campaign leads ready to process")

        for campaign_lead in pending_leads:
            # Check if campaign is still active
            campaign = db.query(Campaign).filter(
                Campaign.id == campaign_lead.campaign_id,
                Campaign.status == CampaignStatus.ACTIVE,
            ).first()

            if not campaign:
                print(f"Campaign {campaign_lead.campaign_id} not active, skipping")
                continue

            previous_status = campaign_lead.status
            previous_current_step = campaign_lead.current_step_index

            if previous_status in (
                CampaignLeadStatus.QUEUED.value,
                CampaignLeadStatus.PROCESSING.value,
            ):
                # Re-dispatch due reservations to recover broker/worker loss.
                step_index = campaign_lead.current_step_index or campaign_lead.last_step_index + 1
            elif previous_status == CampaignLeadStatus.PENDING.value:
                step_index = 1  # Start from first step
            else:
                step_index = campaign_lead.last_step_index + 1

            if step_index <= campaign_lead.last_step_index:
                continue

            approved_draft_exists = (
                db.query(EmailReviewDraft.id)
                .filter(
                    EmailReviewDraft.campaign_lead_id == campaign_lead.id,
                    EmailReviewDraft.step_index == step_index,
                    EmailReviewDraft.status == EmailReviewStatus.APPROVED.value,
                )
                .first()
            )
            if approved_draft_exists is not None:
                continue

            if previous_status != CampaignLeadStatus.QUEUED.value:
                reserve_query = db.query(CampaignLead).filter(
                    CampaignLead.id == campaign_lead.id,
                    CampaignLead.status == previous_status,
                    CampaignLead.next_run_at == campaign_lead.next_run_at,
                    CampaignLead.replied_at.is_(None),
                )
                if previous_status == CampaignLeadStatus.PROCESSING.value:
                    reserve_query = reserve_query.filter(
                        CampaignLead.updated_at <= now - timedelta(minutes=31)
                    )

                reserved_rows = reserve_query.update(
                    {
                        CampaignLead.status: CampaignLeadStatus.QUEUED.value,
                        CampaignLead.current_step_index: step_index,
                        CampaignLead.updated_at: now,
                    },
                    synchronize_session=False,
                )

                if reserved_rows != 1:
                    db.rollback()
                    continue

                db.commit()

            try:
                print(f"Triggering step {step_index} for campaign_lead {campaign_lead.id}")
                run_sequence_step.apply_async(
                    args=[str(campaign_lead.id), step_index],
                    task_id=f"campaign-lead-{campaign_lead.id}-step-{step_index}",
                )
            except Exception:
                # Keep the due time unchanged so Beat can recover the dispatch.
                if previous_status != CampaignLeadStatus.QUEUED.value:
                    release_status = (
                        CampaignLeadStatus.QUEUED.value
                        if previous_status == CampaignLeadStatus.PROCESSING.value
                        else previous_status
                    )
                    db.query(CampaignLead).filter(
                        CampaignLead.id == campaign_lead.id,
                        CampaignLead.status == CampaignLeadStatus.QUEUED.value,
                        CampaignLead.current_step_index == step_index,
                    ).update(
                        {
                            CampaignLead.status: release_status,
                            CampaignLead.current_step_index: previous_current_step,
                            CampaignLead.updated_at: now,
                        },
                        synchronize_session=False,
                    )
                    db.commit()
                raise
        
    except Exception as e:
        print(f"Error in check_pending_campaigns: {str(e)}")
        import traceback
        traceback.print_exc()
        db.rollback()
    finally:
        db.close()


def render_template(template: str, lead: Lead) -> str:
    """
    Render email template with lead data.
    
    Simple placeholder replacement for now.
    Supports: {{first_name}}, {{last_name}}, {{company}}, {{title}}
    
    Args:
        template: Template string
        lead: Lead object
        
    Returns:
        Rendered template
    """
    values = {
        "first_name": lead.first_name or "",
        "last_name": lead.last_name or "",
        "company": lead.company or "",
        "title": lead.title or "",
        "email": lead.email or "",
        "phone": lead.phone or lead.contact_phone or "",
    }
    return re.sub(
        r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}",
        lambda match: values.get(match.group(1).lower(), match.group(0)),
        template,
    )

def render_template_with_sender(template: str, lead: Lead, sender_name: str) -> str:
    """Render email template with lead data and sender name."""
    result = render_template(template, lead)
    return re.sub(
        r"\{\{\s*sender_name\s*\}\}",
        lambda _: sender_name or "",
        result,
        flags=re.IGNORECASE,
    )


@celery_app.task(
    name="run_sequence_step",
    bind=True,
    acks_late=True,
    reject_on_worker_lost=True,
)
def run_sequence_step(self, campaign_lead_id: str, step_index: int):
    """
    Execute a specific sequence step for a campaign lead.
    
    Args:
        campaign_lead_id: CampaignLead ID
        step_index: Step index to execute (1-based)
    """
    db = SessionLocal()
    
    try:
        # Load campaign lead
        campaign_lead = db.query(CampaignLead).filter(
            CampaignLead.id == UUID(campaign_lead_id)
        ).first()
        
        if not campaign_lead:
            print(f"CampaignLead {campaign_lead_id} not found")
            return
        
        if campaign_lead.status in (
            CampaignLeadStatus.STOPPED.value,
            CampaignLeadStatus.COMPLETED.value,
        ):
            return
        
        if campaign_lead.replied_at is not None:
            print(f"CampaignLead {campaign_lead_id} has replied, stopping sequence")
            campaign_lead.status = CampaignLeadStatus.STOPPED.value
            if campaign_lead.stop_reason is None:
                campaign_lead.stop_reason = 'reply_received'
            db.commit()
            return

        now = datetime.utcnow()
        if campaign_lead.next_run_at is None or campaign_lead.next_run_at > now:
            logger.info("Campaign lead %s is not due for step %s", campaign_lead_id, step_index)
            return

        if campaign_lead.status == CampaignLeadStatus.PENDING.value:
            eligible_step = 1
        elif campaign_lead.status == CampaignLeadStatus.QUEUED.value:
            eligible_step = campaign_lead.current_step_index
        elif campaign_lead.status == CampaignLeadStatus.IN_PROGRESS.value:
            eligible_step = campaign_lead.last_step_index + 1
        else:
            return

        if step_index != eligible_step or step_index <= campaign_lead.last_step_index:
            logger.info(
                "Ignoring stale step %s for campaign lead %s (eligible step %s)",
                step_index,
                campaign_lead_id,
                eligible_step,
            )
            return
        
        # Load campaign
        campaign = db.query(Campaign).filter(
            Campaign.id == campaign_lead.campaign_id
        ).first()
        
        if not campaign or campaign.status != CampaignStatus.ACTIVE:
            logger.info("Campaign %s is missing or inactive; skipping step", campaign_lead.campaign_id)
            return
        
        # Load sequence step
        step = db.query(SequenceStep).filter(
            SequenceStep.campaign_id == campaign.id,
            SequenceStep.step_index == step_index
        ).first()
        
        if not step:
            locked_lead = db.query(CampaignLead).filter(
                CampaignLead.id == campaign_lead.id
            ).with_for_update().populate_existing().first()
            if (
                locked_lead
                and locked_lead.replied_at is None
                and locked_lead.status not in (
                    CampaignLeadStatus.STOPPED.value,
                    CampaignLeadStatus.COMPLETED.value,
                )
                and locked_lead.next_run_at is not None
                and locked_lead.next_run_at <= datetime.utcnow()
                and step_index == locked_lead.last_step_index + 1
            ):
                locked_lead.status = CampaignLeadStatus.COMPLETED.value
                locked_lead.next_run_at = None
                db.commit()
            print(f"Campaign completed for lead {campaign_lead.lead_id}")
            return
        
        # Load lead
        lead = db.query(Lead).filter(
            Lead.id == campaign_lead.lead_id
        ).first()
        
        if not lead:
            print(f"Lead {campaign_lead.lead_id} not found")
            return
            
        # Campaign Protection: Check email SendEligibility
        from app.models.lead_score import LeadScore, SendEligibility
        
        lead_score = db.query(LeadScore).filter(
            LeadScore.contact_id == lead.id
        ).first()
        
        if lead_score and lead_score.send_eligibility == SendEligibility.REJECTED.value:
            print(f"Lead {lead.id} email is REJECTED, stopping campaign")
            campaign_lead.status = CampaignLeadStatus.STOPPED.value
            campaign_lead.stop_reason = 'email_rejected'
            db.commit()

            AuditLogger.log_dnc_send_attempt(
                db=db,
                lead_id=lead.id,
                campaign_id=campaign.id,
                blocked=True
            )
            return
        
        # Week 3: Check if lead is marked do_not_contact
        if lead.do_not_contact or lead.is_do_not_contact:
            print(f"Lead {lead.id} is marked do_not_contact, stopping campaign")
            campaign_lead.status = CampaignLeadStatus.STOPPED.value
            if campaign_lead.stop_reason is None:
                campaign_lead.stop_reason = 'do_not_contact'
            db.commit()

            # Audit log the blocked send attempt
            AuditLogger.log_dnc_send_attempt(
                db=db,
                lead_id=lead.id,
                campaign_id=campaign.id,
                blocked=True
            )
            return

        if lead.unsubscribed_at is not None:
            campaign_lead.status = CampaignLeadStatus.STOPPED.value
            if campaign_lead.stop_reason is None:
                campaign_lead.stop_reason = 'unsubscribed'
            campaign_lead.next_run_at = None
            campaign_lead.updated_at = datetime.utcnow()
            db.commit()
            return

        # Enforce daily warmup send cap and pause when limit reached
        deferred_until = enforce_campaign_send_limit(
            db=db,
            campaign_id=campaign.id,
            campaign_lead_id=campaign_lead.id,
            user_id=campaign.user_id,
        )

        if deferred_until is not None:
            logger.info(
                "Daily quota reached for user %s; deferred campaign_lead %s until %s",
                campaign.user_id,
                campaign_lead.id,
                deferred_until,
            )
            return

        behavior = get_user_sending_behavior(db=db, user_id=campaign.user_id)
        should_pause_campaign = enforce_behavior_safety(
            db=db,
            campaign=campaign,
            bounce_rate=behavior["bounce_rate"],
            spam_rate=behavior["spam_rate"],
        )
        if should_pause_campaign:
            logger.warning(
                "Campaign %s paused due to behavior thresholds (bounce_rate=%.4f, spam_rate=%.4f)",
                campaign.id,
                behavior["bounce_rate"],
                behavior["spam_rate"],
            )
            campaign_lead.status = CampaignLeadStatus.STOPPED.value
            campaign_lead.stop_reason = "Campaign paused due to bounce/spam rate"
            db.commit()
            return

        domain_auth = get_user_domain_authentication(db=db, user_id=campaign.user_id)
        
        # Get user for sender name
        from app.models.user import User
        user = db.query(User).filter(User.id == campaign.user_id).first()
        sender_name = user.full_name if user and user.full_name else (user.email.split('@')[0] if user else 'Your Company')
        
        # Generate email content (AI or template)
        subject = render_template_with_sender(step.subject_template or "", lead, sender_name)
        body = render_template_with_sender(step.body_template or "", lead, sender_name)
        approved_draft: Optional[EmailReviewDraft] = None

        existing_step_draft = (
            db.query(EmailReviewDraft)
            .filter(
                EmailReviewDraft.campaign_lead_id == campaign_lead.id,
                EmailReviewDraft.step_index == step_index,
            )
            .first()
        )
        if existing_step_draft is not None:
            if (
                existing_step_draft.org_id != campaign.user_id
                or existing_step_draft.campaign_id != campaign.id
                or existing_step_draft.lead_id != lead.id
            ):
                logger.warning(
                    "Ignoring mismatched review draft %s for campaign_lead %s",
                    existing_step_draft.id,
                    campaign_lead.id,
                )
                return
            if existing_step_draft.status == EmailReviewStatus.PENDING.value:
                campaign_lead.status = CampaignLeadStatus.AWAITING_REVIEW.value
                campaign_lead.current_step_index = step_index
                campaign_lead.next_run_at = None
                campaign_lead.updated_at = datetime.utcnow()
                db.commit()
                return
            if existing_step_draft.status == EmailReviewStatus.REJECTED.value:
                campaign_lead.status = CampaignLeadStatus.STOPPED.value
                campaign_lead.stop_reason = "email_review_rejected"
                campaign_lead.next_run_at = None
                campaign_lead.updated_at = datetime.utcnow()
                db.commit()
                return
            if existing_step_draft.status == EmailReviewStatus.APPROVED.value:
                approved_draft = existing_step_draft
                subject = approved_draft.subject
                body = approved_draft.body

        if approved_draft is None and step_index == 1:
            # Use AI only if enabled and we haven't exhausted our 3 retries.
            # If we are on retry 3, we skip AI and fallback to the static template.
            if step.use_ai_generation and self.request.retries < 3:
                try:
                    logger.info(f"Generating AI email for lead {lead.id} using tone={step.ai_tone}, goal={step.ai_goal}")
                    from app.services.quota import (
                        QuotaExceededError,
                        commit_ai_generation_quota,
                        release_ai_generation_quota,
                        reserve_ai_generation_quota,
                    )

                    reserve_ai_generation_quota(db, campaign.user_id, count=1)
                    ai_committed = False
                    # Research lead first so AI prompt has fresh personalization context.
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    try:
                        try:
                            researched_notes, _ = loop.run_until_complete(research_lead_with_status(lead))
                            if researched_notes:
                                lead.research_notes = researched_notes
                                db.commit()
                                db.refresh(lead)
                                logger.info("Lead research completed before AI generation for %s", lead.id)
                        except Exception as exc:
                            logger.warning("Lead research failed for %s (continuing): %s", lead.id, exc)

                        # Generate personalized email using AI (run async function in sync context)
                        generated = loop.run_until_complete(generate_email(
                            lead=lead,
                            sender_name=sender_name,
                            tone=step.ai_tone or 'professional',
                            goal=step.ai_goal or 'schedule a meeting',
                            product_description=step.product_description or ''
                        ))
                        commit_ai_generation_quota(db, campaign.user_id, count=1)
                        ai_committed = True
                    except Exception:
                        if not ai_committed:
                            release_ai_generation_quota(db, campaign.user_id, count=1)
                        raise
                    finally:
                        loop.close()
                    
                    # Extract subject and body from GeneratedEmail object
                    subject = generated.subject
                    body = generated.body

                    if generated.review_required:
                        review_time = datetime.utcnow()
                        cl_id = campaign_lead.id
                        camp_id = campaign.id
                        org_id = campaign.user_id
                        ld_id = lead.id
                        references_header = f"<campaign-{camp_id}-lead-{ld_id}@prosario.ai>"
                        target_draft = (
                            db.query(EmailReviewDraft)
                            .filter(
                                EmailReviewDraft.campaign_lead_id == cl_id,
                                EmailReviewDraft.step_index == step_index,
                            )
                            .first()
                        )
                        if not target_draft:
                            draft = EmailReviewDraft(
                                org_id=org_id,
                                campaign_id=camp_id,
                                campaign_lead_id=cl_id,
                                lead_id=ld_id,
                                step_index=step_index,
                                subject=subject,
                                body=body,
                                fallback_used=bool(generated.fallback_used),
                                unsupported_claims=list(generated.unsupported_claims or []),
                                review_required=True,
                                review_reasons=list(generated.review_reasons or []),
                                status=EmailReviewStatus.PENDING.value,
                                in_reply_to=None,
                                references=references_header,
                                created_at=review_time,
                                updated_at=review_time,
                            )
                            try:
                                with db.begin_nested():
                                    db.add(draft)
                                    db.flush()
                                target_draft = draft
                            except IntegrityError:
                                target_draft = (
                                    db.query(EmailReviewDraft)
                                    .filter(
                                        EmailReviewDraft.campaign_lead_id == cl_id,
                                        EmailReviewDraft.step_index == step_index,
                                    )
                                    .first()
                                )

                        if (
                            not target_draft
                            or target_draft.org_id != org_id
                            or target_draft.campaign_id != camp_id
                            or target_draft.lead_id != ld_id
                            or target_draft.step_index != step_index
                            or target_draft.status != EmailReviewStatus.PENDING.value
                        ):
                            db.rollback()
                            logger.warning(
                                "Cannot transition campaign_lead %s to awaiting_review: matching pending draft not found.",
                                cl_id,
                            )
                            return

                        updated_rows = (
                            db.query(CampaignLead)
                            .filter(
                                CampaignLead.id == cl_id,
                                CampaignLead.last_step_index == step_index - 1,
                                CampaignLead.replied_at.is_(None),
                                CampaignLead.status.in_([
                                    CampaignLeadStatus.PENDING.value,
                                    CampaignLeadStatus.QUEUED.value,
                                    CampaignLeadStatus.IN_PROGRESS.value,
                                ]),
                            )
                            .update(
                                {
                                    CampaignLead.status: CampaignLeadStatus.AWAITING_REVIEW.value,
                                    CampaignLead.current_step_index: step_index,
                                    CampaignLead.next_run_at: None,
                                    CampaignLead.updated_at: review_time,
                                },
                                synchronize_session=False,
                            )
                        )
                        if updated_rows == 1:
                            db.commit()
                        else:
                            db.rollback()
                        logger.info(
                            "AI email for campaign_lead %s step %d requires human review; draft persisted without sending.",
                            cl_id,
                            step_index,
                        )
                        return

                    logger.info(f"AI generated email for {lead.email}: subject='{subject[:50]}...'")
                    
                except Exception as e:
                    logger.error(f"AI generation failed for lead {lead.id}: {e}. Falling back to templates.")
        elif approved_draft is None:
            # Step 2+: Use static follow-up template (no AI generation)
            body = render_template_with_sender(step.body_template or "", lead, sender_name)
            
            previous_log = (
                db.query(SendingLog)
                .filter(
                    SendingLog.campaign_id == campaign.id,
                    SendingLog.lead_id == lead.id,
                    SendingLog.step_index == step_index - 1,
                    SendingLog.status == SendStatus.SENT,
                )
                .order_by(SendingLog.sent_at.desc())
                .first()
            )
            
            if not previous_log:
                logger.info("Previous step email hasn't finished sending. Deferring follow-up for 60 seconds.")
                raise self.retry(countdown=60)
                
            if previous_log.subject:
                subject = previous_log.subject if str(previous_log.subject).lower().startswith("re:") else f"Re: {previous_log.subject}"

        analysis = analyze_email(
            email_body=body,
            company_name=lead.company if step_index == 1 else None,
            bounce_rate=behavior["bounce_rate"],
            spam_rate=behavior["spam_rate"],
            spf_configured=domain_auth["spf_configured"],
            dkim_configured=domain_auth["dkim_configured"],
        )

        if not can_send_email(analysis):
            # If the email was AI generated (step 1 only), we can retry generation up to 3 times
            is_ai_generated_this_run = (step_index == 1 and step.use_ai_generation and self.request.retries < 3)
            
            if is_ai_generated_this_run:
                logger.warning(
                    "Blocked send for campaign_lead %s due to spam check: %s. Retrying AI generation (attempt %d/3).",
                    campaign_lead.id,
                    analysis["issues"],
                    self.request.retries + 1
                )
                raise self.retry(countdown=10, max_retries=3)
                
            campaign_lead.status = CampaignLeadStatus.STOPPED.value
            campaign_lead.stop_reason = "spam_check_blocked" if not is_ai_generated_this_run else "spam_check_blocked_after_retries"
            db.commit()
            logger.warning(
                "Blocked send for campaign_lead %s due to critical spam check: %s",
                campaign_lead.id,
                analysis["issues"],
            )
            return

        if analysis["level"] == "warning":
            logger.warning(
                "Spam warning for campaign_lead %s: %s",
                campaign_lead.id,
                analysis["issues"],
            )
        
        # ---------------------------------------------------------------
        # Threading: look up the root email's Message-ID so follow-ups
        # arrive in the same inbox thread instead of as new conversations.
        # ---------------------------------------------------------------
        in_reply_to: Optional[str] = None
        references: Optional[str] = None

        if step_index > 1:
            root_log = (
                db.query(SendingLog)
                .filter(
                    SendingLog.campaign_id == campaign.id,
                    SendingLog.lead_id == lead.id,
                    SendingLog.step_index == 1,
                    SendingLog.status == SendStatus.SENT,
                )
                .order_by(SendingLog.sent_at.asc())
                .first()
            )

            root_message_id = (
                (root_log.provider_message_id or root_log.message_id)
                if root_log
                else None
            )
            if root_message_id:
                in_reply_to = root_message_id
                references = root_message_id
                logger.info(
                    "Threading follow-up (step %d) for lead %s onto root message_id=%s",
                    step_index, lead.id, in_reply_to,
                )
            else:
                # Fallback: send normally — do not fail the campaign
                logger.warning(
                    "No root message_id found for campaign=%s lead=%s; sending step %d unthreaded",
                    campaign.id, lead.id, step_index,
                )
        else:
            # Step 1: Assign a unique References header to break subject-based threading
            # so that different campaigns with the same subject don't merge in Gmail.
            references = f"<campaign-{campaign.id}-lead-{lead.id}@prosario.ai>"

        # Claim the step with a compare-and-set update. Keeping this transaction
        # open through broker enqueue makes competing Beat/ETA tasks lose the
        # processing-state predicate after the winner commits.
        claim_time = datetime.utcnow()
        claimed_rows = db.query(CampaignLead).filter(
            CampaignLead.id == campaign_lead.id,
            CampaignLead.last_step_index == step_index - 1,
            CampaignLead.next_run_at.isnot(None),
            CampaignLead.next_run_at <= claim_time,
            CampaignLead.replied_at.is_(None),
            or_(
                CampaignLead.status.in_([
                    CampaignLeadStatus.PENDING.value,
                    CampaignLeadStatus.IN_PROGRESS.value,
                ]),
                and_(
                    CampaignLead.status == CampaignLeadStatus.QUEUED.value,
                    CampaignLead.current_step_index == step_index,
                ),
            ),
        ).update(
            {
                CampaignLead.status: CampaignLeadStatus.PROCESSING.value,
                CampaignLead.current_step_index: step_index,
                CampaignLead.updated_at: claim_time,
            },
            synchronize_session=False,
        )
        if claimed_rows != 1:
            db.rollback()
            return

        locked_lead = db.query(CampaignLead).filter(
            CampaignLead.id == campaign_lead.id
        ).with_for_update().populate_existing().first()
        current_campaign = db.query(Campaign).filter(
            Campaign.id == campaign.id
        ).populate_existing().first()
        now = datetime.utcnow()
        if (
            not locked_lead
            or not current_campaign
            or current_campaign.status != CampaignStatus.ACTIVE
            or locked_lead.replied_at is not None
            or locked_lead.status in (
                CampaignLeadStatus.STOPPED.value,
                CampaignLeadStatus.COMPLETED.value,
            )
            or locked_lead.next_run_at is None
            or locked_lead.next_run_at > now
            or step_index != locked_lead.last_step_index + 1
        ):
            db.rollback()
            return

        # Commit the PROCESSING claim before calling the broker so row locks are
        # never held across network I/O; restore QUEUED if dispatch fails.
        cl_id = locked_lead.id
        camp_user_id = str(campaign.user_id)
        lead_email = lead.email
        ld_id = str(lead.id)
        camp_id = str(campaign.id)
        db.commit()

        try:
            send_email_task.delay(
                user_id=camp_user_id,
                to_email=lead_email,
                subject=subject,
                body=body,
                lead_id=ld_id,
                campaign_id=camp_id,
                step_index=step_index,
                campaign_lead_id=str(cl_id),
                in_reply_to=in_reply_to,
                references=references,
            )
        except Exception as exc:
            logger.warning(
                "Broker enqueue failed in run_sequence_step for campaign_lead %s step %d (restoring QUEUED): %s",
                cl_id,
                step_index,
                exc,
            )
            db.query(CampaignLead).filter(
                CampaignLead.id == cl_id,
                CampaignLead.status == CampaignLeadStatus.PROCESSING.value,
                CampaignLead.updated_at == claim_time,
            ).update(
                {
                    CampaignLead.status: CampaignLeadStatus.QUEUED.value,
                    CampaignLead.updated_at: datetime.utcnow(),
                },
                synchronize_session=False,
            )
            db.commit()
            raise
            
    except Exception as e:
        print(f"Error in run_sequence_step: {str(e)}")
        raise
    finally:
        db.close()
