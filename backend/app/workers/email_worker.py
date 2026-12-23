"""Celery tasks for email sending."""
from typing import Optional
from uuid import UUID
from datetime import datetime, timedelta
from dataclasses import dataclass
import random
import time
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.celery_app import celery_app
from app.database import SessionLocal
from app.models.campaign import Campaign, CampaignStatus
from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
from app.models.email_provider import EmailProviderSettings
from app.models.lead import Lead
from app.models.email_review_draft import EmailReviewDraft, EmailReviewStatus
from app.models.lead_score import LeadScore, SendEligibility
from app.models.sequence_step import SequenceStep
from app.models.sending_log import SendingLog, SendStatus
from app.services.email_sender import (
    EmailSendResult,
    ProviderOutcome,
    ProviderSendError,
    send_email,
)
from app.services.campaign_step_finalizer import (
    CampaignStepFinalization,
    enqueue_finalized_campaign_step,
    finalize_campaign_step,
)
from app.services.campaign_guard import (
    lock_user_daily_send_capacity,
    next_utc_day_window_start,
)
from app.services.redis_service import RedisService
import logging

logger = logging.getLogger(__name__)

CAMPAIGN_SEND_LEASE = timedelta(minutes=31)


@dataclass
class CampaignSendContext:
    campaign: Campaign
    campaign_lead: CampaignLead
    lead: Lead
    provider: EmailProviderSettings


def _validate_campaign_send(
    db: Session,
    *,
    user_id: UUID,
    campaign_id: UUID,
    campaign_lead_id: UUID,
    lead_id: UUID,
    to_email: str,
    step_index: int,
    now: datetime,
    subject: Optional[str] = None,
    body: Optional[str] = None,
) -> tuple[Optional[CampaignSendContext], Optional[str]]:
    enrollment = db.query(CampaignLead).filter(
        CampaignLead.id == campaign_lead_id
    ).first()
    if not enrollment:
        return None, "campaign_step_missing"
    lead = db.query(Lead).filter(
        Lead.id == enrollment.lead_id
    ).with_for_update().first()
    campaign_lead = db.query(CampaignLead).filter(
        CampaignLead.id == campaign_lead_id
    ).with_for_update().first()
    campaign = db.query(Campaign).filter(
        Campaign.id == campaign_id
    ).with_for_update().first()

    if not campaign_lead or not campaign:
        return None, "campaign_step_missing"
    if campaign_lead.lead_id != enrollment.lead_id:
        return None, "lead_enrollment_mismatch"
    if campaign.user_id != user_id:
        return None, "campaign_owner_mismatch"
    if campaign_lead.campaign_id != campaign.id:
        return None, "campaign_lead_mismatch"
    if campaign_lead.lead_id != lead_id:
        return None, "lead_enrollment_mismatch"

    if not lead:
        return None, "lead_missing"
    if lead.email != to_email:
        return None, "recipient_mismatch"
    if campaign.status != CampaignStatus.ACTIVE:
        return None, "campaign_inactive"
    if campaign_lead.replied_at is not None:
        return None, "campaign_replied"
    if campaign_lead.status in (
        CampaignLeadStatus.STOPPED.value,
        CampaignLeadStatus.COMPLETED.value,
    ):
        return None, "campaign_lead_terminal"
    if lead.do_not_contact or lead.is_do_not_contact:
        return None, "blocked_dnc"
    if lead.unsubscribed_at is not None:
        return None, "blocked_unsubscribed"

    lead_score = db.query(LeadScore).filter(
        LeadScore.contact_id == lead.id
    ).first()
    if lead_score and lead_score.send_eligibility == SendEligibility.REJECTED.value:
        return None, "blocked_rejected"

    sequence_step = db.query(SequenceStep).filter(
        SequenceStep.campaign_id == campaign.id,
        SequenceStep.step_index == step_index,
    ).first()
    if not sequence_step:
        return None, "stale_campaign_step"

    if campaign_lead.status == CampaignLeadStatus.AWAITING_REVIEW.value:
        return None, "email_review_not_approved"

    review_draft = db.query(EmailReviewDraft).filter(
        EmailReviewDraft.campaign_lead_id == campaign_lead.id,
        EmailReviewDraft.step_index == step_index,
    ).with_for_update().first()
    if review_draft is not None:
        if (
            review_draft.org_id != campaign.user_id
            or review_draft.lead_id != lead.id
            or review_draft.campaign_id != campaign.id
        ):
            return None, "email_review_mismatch"
        if review_draft.status != EmailReviewStatus.APPROVED.value:
            return None, "email_review_not_approved"
        if subject is not None and body is not None and (
            review_draft.subject != subject or review_draft.body != body
        ):
            return None, "email_review_content_mismatch"
    elif (
        step_index == 1
        and sequence_step.use_ai_generation
    ):
        return None, "email_review_record_missing"

    eligible_before_dispatch = (
        campaign_lead.last_step_index == step_index - 1
        and campaign_lead.status in (
            CampaignLeadStatus.PENDING.value,
            CampaignLeadStatus.QUEUED.value,
            CampaignLeadStatus.PROCESSING.value,
            CampaignLeadStatus.IN_PROGRESS.value,
        )
        and campaign_lead.next_run_at is not None
        and campaign_lead.next_run_at <= now
    )
    eligible_after_dispatch = (
        campaign_lead.last_step_index == step_index
        and campaign_lead.current_step_index == step_index
    )
    if not (eligible_before_dispatch or eligible_after_dispatch):
        return None, "stale_campaign_step"

    if step_index > 1:
        preceding_send = db.query(SendingLog).filter(
            SendingLog.campaign_lead_id == campaign_lead.id,
            SendingLog.step_index == step_index - 1,
            SendingLog.status == SendStatus.SENT,
        ).first()
        if not preceding_send:
            preceding_send = db.query(SendingLog).filter(
                SendingLog.campaign_id == campaign.id,
                SendingLog.lead_id == campaign_lead.lead_id,
                SendingLog.step_index == step_index - 1,
                SendingLog.status == SendStatus.SENT,
            ).first()
        if not preceding_send:
            return None, "preceding_step_not_sent"

    providers = db.query(EmailProviderSettings).filter(
        EmailProviderSettings.user_id == campaign.user_id,
    ).all()
    if not providers:
        return None, "provider_not_configured"
    if len(providers) != 1:
        return None, "provider_configuration_ambiguous"
    provider = providers[0]

    return CampaignSendContext(campaign, campaign_lead, lead, provider), None


def _set_campaign_lead_not_sent(
    campaign_lead: Optional[CampaignLead],
    reason: str,
    now: datetime,
) -> None:
    if not campaign_lead:
        return
    if reason in (
        "blocked_dnc",
        "blocked_unsubscribed",
        "blocked_rejected",
        "campaign_replied",
    ):
        campaign_lead.status = CampaignLeadStatus.STOPPED.value
        if campaign_lead.stop_reason is None:
            campaign_lead.stop_reason = {
                "blocked_dnc": "do_not_contact",
                "blocked_unsubscribed": "unsubscribed",
                "blocked_rejected": "email_rejected",
                "campaign_replied": "reply_received",
            }[reason]
        campaign_lead.next_run_at = None
    elif reason == "campaign_inactive" and campaign_lead.status not in (
        CampaignLeadStatus.STOPPED.value,
        CampaignLeadStatus.COMPLETED.value,
    ):
        campaign_lead.status = (
            CampaignLeadStatus.PENDING.value
            if campaign_lead.last_step_index == 0
            else CampaignLeadStatus.IN_PROGRESS.value
        )
    campaign_lead.updated_at = now


def _is_state_blocker(reason: str) -> bool:
    return reason in (
        "campaign_inactive",
        "campaign_replied",
        "blocked_dnc",
        "blocked_unsubscribed",
        "blocked_rejected",
    )


def _stop_for_ambiguous_provider_outcome(
    db: Session,
    campaign_lead: Optional[CampaignLead],
    sending_log: SendingLog,
    reason: str,
    now: datetime,
) -> None:
    sending_log.status = SendStatus.AMBIGUOUS
    sending_log.error_message = reason[:1000]
    sending_log.failed_at = now
    _set_campaign_lead_not_sent(campaign_lead, "provider_outcome_unknown", now)
    if campaign_lead and campaign_lead.status != CampaignLeadStatus.STOPPED.value:
        campaign_lead.status = CampaignLeadStatus.STOPPED.value
        if campaign_lead.stop_reason is None:
            campaign_lead.stop_reason = "provider_outcome_unknown"
        campaign_lead.next_run_at = None


def _mark_campaign_send_failed(
    *,
    campaign_lead_id: UUID,
    sending_log_id: UUID,
    error: ProviderSendError,
    retrying: bool,
) -> None:
    db = SessionLocal()
    try:
        reference = db.query(SendingLog).filter(
            SendingLog.id == sending_log_id
        ).first()
        if not reference:
            return
        if reference.lead_id:
            db.query(Lead).filter(
                Lead.id == reference.lead_id
            ).with_for_update().first()
        campaign_lead = db.query(CampaignLead).filter(
            CampaignLead.id == campaign_lead_id
        ).with_for_update().first()
        sending_log = db.query(SendingLog).filter(
            SendingLog.id == sending_log_id
        ).with_for_update().first()
        if not sending_log or sending_log.status != SendStatus.SENDING:
            db.rollback()
            return

        now = datetime.utcnow()
        sending_log.status = SendStatus.FAILED
        sending_log.error_message = (
            f"not_sent:{error.outcome.value}: {error}"[:1000]
        )
        sending_log.failed_at = now
        if (
            campaign_lead
            and not retrying
            and campaign_lead.status not in (
                CampaignLeadStatus.STOPPED.value,
                CampaignLeadStatus.COMPLETED.value,
            )
        ):
            campaign_lead.status = CampaignLeadStatus.STOPPED.value
            if campaign_lead.stop_reason is None:
                campaign_lead.stop_reason = "provider_send_failed"
            campaign_lead.next_run_at = None
            campaign_lead.updated_at = now
        db.commit()
    except Exception:
        db.rollback()
        logger.exception(
            "Could not persist definite provider failure for campaign_lead=%s",
            campaign_lead_id,
        )
    finally:
        db.close()


def _record_standalone_send_outcome(
    *,
    sending_log_id: UUID,
    outcome: ProviderOutcome,
    send_result: Optional[EmailSendResult] = None,
    error: Optional[ProviderSendError] = None,
) -> bool:
    db = SessionLocal()
    try:
        sending_log = db.query(SendingLog).filter(
            SendingLog.id == sending_log_id
        ).with_for_update().first()
        if not sending_log:
            return False

        now = datetime.utcnow()
        if outcome == ProviderOutcome.ACCEPTED:
            if sending_log.status not in (
                SendStatus.SENDING,
                SendStatus.AMBIGUOUS,
                SendStatus.SENT,
            ):
                db.rollback()
                return False
            sending_log.status = SendStatus.SENT
            sending_log.sent_at = sending_log.sent_at or now
            sending_log.error_message = None
            sending_log.failed_at = None
            if send_result:
                sending_log.provider_message_id = send_result.rfc_message_id
                sending_log.provider_request_id = send_result.provider_request_id
                if (
                    sending_log.step_index == 1
                    and sending_log.message_id != send_result.rfc_message_id
                ):
                    collision = db.query(SendingLog).filter(
                        SendingLog.message_id == send_result.rfc_message_id,
                        SendingLog.id != sending_log.id,
                    ).first()
                    if not collision:
                        sending_log.message_id = send_result.rfc_message_id
        elif outcome == ProviderOutcome.AMBIGUOUS:
            if sending_log.status == SendStatus.SENDING:
                sending_log.status = SendStatus.AMBIGUOUS
                sending_log.error_message = (
                    f"provider_outcome_unknown: {error}"[:1000]
                    if error
                    else "provider_outcome_unknown"
                )
                sending_log.failed_at = now
        elif sending_log.status == SendStatus.SENDING:
            sending_log.status = SendStatus.FAILED
            sending_log.error_message = (
                f"not_sent:{outcome.value}: {error}"[:1000]
                if error
                else f"not_sent:{outcome.value}"
            )
            sending_log.failed_at = now

        db.commit()
        return True
    except Exception:
        db.rollback()
        logger.exception(
            "Could not persist provider outcome for sending_log=%s",
            sending_log_id,
        )
        return False
    finally:
        db.close()


def _send_claim_result(sending_log: SendingLog) -> dict:
    if sending_log.status == SendStatus.SENT:
        return {"status": "duplicate_db", "message_id": sending_log.message_id}
    if sending_log.status == SendStatus.AMBIGUOUS:
        return {"status": "provider_outcome_unknown", "message_id": sending_log.message_id}
    if sending_log.status in (SendStatus.CLAIMED, SendStatus.SENDING):
        return {"status": "send_in_progress", "message_id": sending_log.message_id}
    return {"status": "send_not_claimed", "message_id": sending_log.message_id}


def _claim_campaign_step(
    *,
    user_id: UUID,
    campaign_id: UUID,
    campaign_lead_id: UUID,
    lead_id: UUID,
    to_email: str,
    subject: str,
    body: str,
    step_index: int,
    message_id: str,
    retry_count: int,
) -> dict:
    db = SessionLocal()
    db.expire_on_commit = False
    try:
        now = datetime.utcnow()
        context, reason = _validate_campaign_send(
            db,
            user_id=user_id,
            campaign_id=campaign_id,
            campaign_lead_id=campaign_lead_id,
            lead_id=lead_id,
            to_email=to_email,
            step_index=step_index,
            now=now,
            subject=subject,
            body=body,
        )
        if reason:
            if reason in (
                "campaign_inactive",
                "campaign_replied",
                "campaign_lead_terminal",
            ):
                existing_log = db.query(SendingLog).filter(
                    SendingLog.campaign_lead_id == campaign_lead_id,
                    SendingLog.step_index == step_index,
                ).with_for_update().first()
                if existing_log and existing_log.status in (
                    SendStatus.SENT,
                    SendStatus.CLAIMED,
                    SendStatus.SENDING,
                    SendStatus.AMBIGUOUS,
                ):
                    if (
                        existing_log.status == SendStatus.SENDING
                        and (
                            existing_log.created_at is None
                            or now - existing_log.created_at >= CAMPAIGN_SEND_LEASE
                        )
                    ):
                        campaign_lead = db.query(CampaignLead).filter(
                            CampaignLead.id == campaign_lead_id
                        ).with_for_update().first()
                        _stop_for_ambiguous_provider_outcome(
                            db,
                            campaign_lead,
                            existing_log,
                            "Provider request exceeded its worker lease; delivery outcome is unknown.",
                            now,
                        )
                        db.commit()
                    return _send_claim_result(existing_log)

            if _is_state_blocker(reason):
                campaign_lead = db.query(CampaignLead).filter(
                    CampaignLead.id == campaign_lead_id
                ).with_for_update().first()
                _set_campaign_lead_not_sent(campaign_lead, reason, now)
            db.commit()
            return {"status": reason, "message_id": message_id}

        sending_log = db.query(SendingLog).filter(
            SendingLog.campaign_lead_id == campaign_lead_id,
            SendingLog.step_index == step_index,
        ).with_for_update().first()
        if not sending_log:
            sending_log = db.query(SendingLog).filter(
                SendingLog.campaign_id == campaign_id,
                SendingLog.lead_id == lead_id,
                SendingLog.step_index == step_index,
            ).order_by(SendingLog.created_at.desc()).with_for_update().first()

        if sending_log:
            age = now - sending_log.created_at if sending_log.created_at else CAMPAIGN_SEND_LEASE
            if sending_log.status == SendStatus.SENT:
                return _send_claim_result(sending_log)
            if sending_log.status == SendStatus.AMBIGUOUS:
                return _send_claim_result(sending_log)
            if sending_log.status == SendStatus.SENDING:
                if age >= CAMPAIGN_SEND_LEASE:
                    _stop_for_ambiguous_provider_outcome(
                        db,
                        context.campaign_lead,
                        sending_log,
                        "Provider request exceeded its worker lease; delivery outcome is unknown.",
                        now,
                    )
                    db.commit()
                    return _send_claim_result(sending_log)
                return _send_claim_result(sending_log)
            if sending_log.status == SendStatus.QUEUED:
                _stop_for_ambiguous_provider_outcome(
                    db,
                    context.campaign_lead,
                    sending_log,
                    "Legacy queued send has no trustworthy provider outcome.",
                    now,
                )
                db.commit()
                return _send_claim_result(sending_log)
            if sending_log.status == SendStatus.CLAIMED and age < CAMPAIGN_SEND_LEASE:
                return _send_claim_result(sending_log)
            if sending_log.status == SendStatus.FAILED and not (
                sending_log.error_message or ""
            ).startswith("not_sent:"):
                return _send_claim_result(sending_log)

        if not lock_user_daily_send_capacity(
            db,
            user_id,
            now=now,
            exclude_sending_log_id=sending_log.id if sending_log else None,
        ):
            context.campaign_lead.status = (
                CampaignLeadStatus.PENDING.value
                if context.campaign_lead.last_step_index == 0
                else CampaignLeadStatus.IN_PROGRESS.value
            )
            context.campaign_lead.current_step_index = step_index
            context.campaign_lead.next_run_at = next_utc_day_window_start(now)
            if context.campaign_lead.stop_reason in (None, "deferred_daily_quota"):
                context.campaign_lead.stop_reason = "deferred_daily_quota"
            context.campaign_lead.updated_at = now
            db.commit()
            return {"status": "quota_deferred", "message_id": message_id}

        if sending_log:
            sending_log.status = SendStatus.CLAIMED
            sending_log.created_at = now
            sending_log.error_message = None
            sending_log.failed_at = None
            sending_log.provider_settings_id = context.provider.id
            sending_log.provider_type = context.provider.provider_type.value
        else:
            sending_log = SendingLog(
                user_id=user_id,
                lead_id=lead_id,
                campaign_id=campaign_id,
                campaign_lead_id=campaign_lead_id,
                provider_settings_id=context.provider.id,
                step_index=step_index,
                provider_type=context.provider.provider_type.value,
                to_email=to_email,
                subject=subject,
                body=body,
                message_id=message_id,
                status=SendStatus.CLAIMED,
                retry_count=retry_count,
                created_at=now,
            )
            db.add(sending_log)

        context.campaign_lead.status = CampaignLeadStatus.PROCESSING.value
        context.campaign_lead.current_step_index = step_index
        context.campaign_lead.updated_at = now
        db.commit()
        return {"status": "claimed", "sending_log_id": sending_log.id}
    except IntegrityError:
        db.rollback()
        existing = db.query(SendingLog).filter(
            SendingLog.campaign_lead_id == campaign_lead_id,
            SendingLog.step_index == step_index,
        ).first()
        if existing:
            return _send_claim_result(existing)
        raise
    finally:
        db.close()


def _mark_campaign_send_started(
    *,
    user_id: UUID,
    campaign_id: UUID,
    campaign_lead_id: UUID,
    lead_id: UUID,
    to_email: str,
    step_index: int,
    sending_log_id: UUID,
) -> tuple[Optional[CampaignSendContext], Optional[str]]:
    db = SessionLocal()
    db.expire_on_commit = False
    try:
        now = datetime.utcnow()
        # Acquire locks in canonical order (Lead -> CampaignLead -> Campaign ->
        # EmailReviewDraft -> SendingLog) to match _claim_campaign_step and
        # prevent PostgreSQL deadlocks under concurrent worker execution.
        context, reason = _validate_campaign_send(
            db,
            user_id=user_id,
            campaign_id=campaign_id,
            campaign_lead_id=campaign_lead_id,
            lead_id=lead_id,
            to_email=to_email,
            step_index=step_index,
            now=now,
        )
        sending_log = db.query(SendingLog).filter(
            SendingLog.id == sending_log_id
        ).with_for_update().first()
        if not sending_log or sending_log.status != SendStatus.CLAIMED:
            db.rollback()
            return None, "send_claim_lost"

        if not reason:
            context, reason = _validate_campaign_send(
                db,
                user_id=user_id,
                campaign_id=campaign_id,
                campaign_lead_id=campaign_lead_id,
                lead_id=lead_id,
                to_email=to_email,
                step_index=step_index,
                now=now,
                subject=sending_log.subject,
                body=sending_log.body,
            )

        if reason:
            sending_log.status = SendStatus.FAILED
            sending_log.error_message = f"not_sent: {reason}"
            sending_log.failed_at = now
            if context is None and _is_state_blocker(reason):
                campaign_lead = db.query(CampaignLead).filter(
                    CampaignLead.id == campaign_lead_id
                ).with_for_update().first()
                _set_campaign_lead_not_sent(campaign_lead, reason, now)
            db.commit()
            return None, reason

        if (
            sending_log.provider_settings_id is not None
            and sending_log.provider_settings_id != context.provider.id
        ):
            sending_log.status = SendStatus.FAILED
            sending_log.error_message = "not_sent: provider_settings_mismatch"
            sending_log.failed_at = now
            db.commit()
            return None, "provider_settings_mismatch"
        sending_log.provider_settings_id = context.provider.id
        sending_log.status = SendStatus.SENDING
        sending_log.created_at = now
        sending_log.retry_count += 1
        context.campaign_lead.status = CampaignLeadStatus.PROCESSING.value
        context.campaign_lead.current_step_index = step_index
        context.campaign_lead.updated_at = now
        db.commit()
        return context, None
    finally:
        db.close()


def _mark_campaign_send_ambiguous(
    *,
    campaign_lead_id: UUID,
    sending_log_id: UUID,
    reason: str,
    provider_message_id: Optional[str] = None,
) -> None:
    db = SessionLocal()
    try:
        reference = db.query(SendingLog).filter(
            SendingLog.id == sending_log_id
        ).first()
        if not reference:
            return
        if reference.lead_id:
            db.query(Lead).filter(
                Lead.id == reference.lead_id
            ).with_for_update().first()
        campaign_lead = db.query(CampaignLead).filter(
            CampaignLead.id == campaign_lead_id
        ).with_for_update().first()
        sending_log = db.query(SendingLog).filter(
            SendingLog.id == sending_log_id
        ).with_for_update().first()
        if sending_log and sending_log.status == SendStatus.SENDING:
            now = datetime.utcnow()
            _stop_for_ambiguous_provider_outcome(
                db, campaign_lead, sending_log, reason, now
            )
            if provider_message_id:
                sending_log.provider_message_id = provider_message_id
            db.commit()
    except Exception:
        db.rollback()
        logger.exception(
            "Could not persist ambiguous provider outcome for campaign_lead=%s",
            campaign_lead_id,
        )
    finally:
        db.close()


def _record_campaign_send_acceptance(
    *,
    sending_log_id: UUID,
    provider_message_id: Optional[str],
    provider_request_id: Optional[str] = None,
    finalized_at: Optional[datetime] = None,
) -> CampaignStepFinalization:
    db = SessionLocal()
    try:
        result = finalize_campaign_step(
            db,
            sending_log_id=sending_log_id,
            finalized_at=finalized_at,
            rfc_message_id=provider_message_id,
            provider_request_id=provider_request_id,
        )
        if result.recorded:
            db.commit()
        else:
            db.rollback()
        return result
    finally:
        db.close()


def _send_campaign_email(
    *,
    user_id: str,
    to_email: str,
    subject: str,
    body: str,
    lead_id: str,
    campaign_id: str,
    campaign_lead_id: str,
    step_index: int,
    message_id: str,
    retry_count: int,
    max_retries: int,
    in_reply_to: Optional[str],
    references: Optional[str],
) -> dict:
    user_uuid = UUID(user_id)
    campaign_uuid = UUID(campaign_id)
    campaign_lead_uuid = UUID(campaign_lead_id)
    lead_uuid = UUID(lead_id)
    claim = _claim_campaign_step(
        user_id=user_uuid,
        campaign_id=campaign_uuid,
        campaign_lead_id=campaign_lead_uuid,
        lead_id=lead_uuid,
        to_email=to_email,
        subject=subject,
        body=body,
        step_index=step_index,
        message_id=message_id,
        retry_count=retry_count,
    )
    if claim["status"] != "claimed":
        return claim

    sending_log_id = claim["sending_log_id"]
    context, reason = _mark_campaign_send_started(
        user_id=user_uuid,
        campaign_id=campaign_uuid,
        campaign_lead_id=campaign_lead_uuid,
        lead_id=lead_uuid,
        to_email=to_email,
        step_index=step_index,
        sending_log_id=sending_log_id,
    )
    if reason:
        return {"status": reason, "message_id": message_id}

    try:
        time.sleep(random.randint(30, 90))
        webhook_custom_args = {
            "prosario_provider_settings_id": str(context.provider.id),
            "prosario_sending_log_id": str(sending_log_id),
            "prosario_user_id": str(user_uuid),
            "prosario_campaign_id": str(campaign_uuid),
            "prosario_campaign_lead_id": str(campaign_lead_uuid),
            "prosario_lead_id": str(lead_uuid),
            "prosario_step_index": str(step_index),
        }
        if context.lead.org_id is not None:
            webhook_custom_args["prosario_org_id"] = str(context.lead.org_id)
        send_result = send_email(
            provider_settings=context.provider,
            to_email=to_email,
            subject=subject,
            body=body,
            in_reply_to=in_reply_to,
            references=references,
            custom_args=webhook_custom_args,
        )
        if isinstance(send_result, EmailSendResult):
            provider_message_id = send_result.rfc_message_id
            provider_request_id = send_result.provider_request_id
        else:
            provider_message_id = send_result
            provider_request_id = None
    except ProviderSendError as exc:
        if exc.outcome != ProviderOutcome.AMBIGUOUS:
            retrying = exc.retryable and retry_count < max_retries
            _mark_campaign_send_failed(
                campaign_lead_id=campaign_lead_uuid,
                sending_log_id=sending_log_id,
                error=exc,
                retrying=retrying,
            )
            if retrying:
                raise
            return {
                "status": exc.outcome.value,
                "message_id": message_id,
            }
        logger.exception(
            "Provider outcome is ambiguous for campaign_lead=%s step=%s",
            campaign_lead_uuid,
            step_index,
        )
        _mark_campaign_send_ambiguous(
            campaign_lead_id=campaign_lead_uuid,
            sending_log_id=sending_log_id,
            reason=f"Provider request outcome unknown: {exc}",
        )
        return {"status": "provider_outcome_unknown", "message_id": message_id}
    except Exception as exc:
        logger.exception(
            "Unexpected provider outcome for campaign_lead=%s step=%s",
            campaign_lead_uuid,
            step_index,
        )
        _mark_campaign_send_ambiguous(
            campaign_lead_id=campaign_lead_uuid,
            sending_log_id=sending_log_id,
            reason=f"Unexpected provider outcome: {exc}",
        )
        return {"status": "provider_outcome_unknown", "message_id": message_id}

    try:
        finalization = _record_campaign_send_acceptance(
            sending_log_id=sending_log_id,
            provider_message_id=provider_message_id,
            provider_request_id=provider_request_id,
            finalized_at=datetime.utcnow(),
        )
        if not finalization.recorded:
            raise RuntimeError("Campaign sending claim changed before acceptance was recorded")
    except Exception as exc:
        logger.exception(
            "Provider accepted campaign email but acceptance could not be committed "
            "for campaign_lead=%s step=%s",
            campaign_lead_uuid,
            step_index,
        )
        _mark_campaign_send_ambiguous(
            campaign_lead_id=campaign_lead_uuid,
            sending_log_id=sending_log_id,
            reason=f"Provider accepted but database commit failed: {exc}",
            provider_message_id=provider_message_id,
        )
        return {"status": "provider_outcome_unknown", "message_id": message_id}

    if finalization.advanced and finalization.next_run_at:
        try:
            enqueue_finalized_campaign_step(
                campaign_lead_id=campaign_lead_uuid,
                step_index=step_index,
                result=finalization,
            )
        except Exception:
            logger.exception(
                "Could not enqueue ETA for campaign_lead=%s step=%s; Beat will recover from next_run_at",
                campaign_lead_uuid,
                step_index + 1,
            )

    return {"status": "sent", "message_id": message_id}


@celery_app.task(
    name="send_email_task",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 5},
    acks_late=True,
    reject_on_worker_lost=True,
)
def send_email_task(
    self,
    user_id: str,
    to_email: str,
    subject: str,
    body: str,
    lead_id: Optional[str] = None,
    campaign_id: Optional[str] = None,
    step_index: Optional[int] = None,
    campaign_lead_id: Optional[str] = None,
    in_reply_to: Optional[str] = None,
    references: Optional[str] = None,
    sending_log_id: Optional[str] = None,
):
    """
    Celery task to send an email with duplicate prevention and threading support.

    Campaign-step claims suppress concurrent duplicate sends. Delivery cannot
    be guaranteed exactly once when a provider outcome or database commit is
    ambiguous.

    Threading: when in_reply_to is supplied, the email is sent as a reply inside
    the same conversation thread (In-Reply-To + References headers set).  When
    in_reply_to is None the email is sent as a fresh message — full backward compat.

    Args:
        user_id:      User ID
        to_email:     Recipient email address
        subject:      Email subject
        body:         Email body
        lead_id:      Optional lead ID for tracking
        campaign_id:  Campaign ID (for threading lookup on subsequent steps)
        step_index:   Sequence step number (for threading lookup)
        campaign_lead_id: Stable campaign enrollment identity for step idempotency
        in_reply_to:  Message-ID of the root email to thread against
        references:   References header (same as in_reply_to for single-anchor threading)
    """
    campaign_context_supplied = (
        campaign_lead_id is not None
        or campaign_id is not None
        or step_index is not None
    )
    campaign_send = (
        campaign_lead_id is not None
        and campaign_id is not None
        and step_index is not None
    )
    if campaign_context_supplied and not campaign_send:
        logger.warning("Incomplete campaign context; refusing email send")
        return {"status": "invalid_campaign_context"}
    if campaign_send and not lead_id:
        return {"status": "invalid_campaign_context"}

    db = SessionLocal()
    db.expire_on_commit = False
    message_id = None

    try:
        # Generate unique message_id for deduplication
        context_parts = []
        if campaign_id:
            context_parts.append(f"campaign:{campaign_id}")
        if step_index is not None:
            context_parts.append(f"step:{step_index}")
        stable_identity = (
            f"campaign-lead:{campaign_lead_id}:step:{step_index}"
            if campaign_send
            else None
        )
        message_id = RedisService.generate_message_id(
            user_id=user_id,
            lead_id=lead_id or "none",
            subject=subject,
            body=body,
            context="|".join(context_parts),
            idempotency_key=stable_identity,
        )

        logger.info(
            "Processing email task: message_id=%s, to=%s, step=%s, threading=%s",
            message_id, to_email, step_index,
            "yes" if in_reply_to else "no",
        )

        if campaign_send:
            db.close()
            return _send_campaign_email(
                user_id=user_id,
                to_email=to_email,
                subject=subject,
                body=body,
                lead_id=lead_id,
                campaign_id=campaign_id,
                campaign_lead_id=campaign_lead_id,
                step_index=step_index,
                message_id=message_id,
                retry_count=self.request.retries,
                max_retries=self.max_retries,
                in_reply_to=in_reply_to,
                references=references,
            )

        # Redis is only a fast duplicate check; database claims reserve quota
        # and are authoritative for all worker sends.
        can_send = RedisService.check_and_mark_sent(message_id)

        if not can_send:
            logger.info("Checking database claim after Redis duplicate: %s", message_id)

        existing_db_log = db.query(SendingLog).filter(
            SendingLog.message_id == message_id,
        ).first()
        if existing_db_log:
            age = (
                datetime.utcnow() - existing_db_log.created_at
                if existing_db_log.created_at
                else CAMPAIGN_SEND_LEASE
            )
            if existing_db_log.status == SendStatus.SENT:
                return {"status": "duplicate_db", "message_id": message_id}
            if existing_db_log.status == SendStatus.AMBIGUOUS:
                return {"status": "provider_outcome_unknown", "message_id": message_id}
            if existing_db_log.status == SendStatus.SENDING:
                if age >= CAMPAIGN_SEND_LEASE:
                    _record_standalone_send_outcome(
                        sending_log_id=existing_db_log.id,
                        outcome=ProviderOutcome.AMBIGUOUS,
                        error=ProviderSendError(
                            ProviderOutcome.AMBIGUOUS,
                            "Provider request exceeded its worker lease",
                        ),
                    )
                    return {"status": "provider_outcome_unknown", "message_id": message_id}
                return {"status": "send_in_progress", "message_id": message_id}
            if existing_db_log.status == SendStatus.QUEUED:
                _record_standalone_send_outcome(
                    sending_log_id=existing_db_log.id,
                    outcome=ProviderOutcome.AMBIGUOUS,
                    error=ProviderSendError(
                        ProviderOutcome.AMBIGUOUS,
                        "Legacy queued send has no trustworthy provider outcome",
                    ),
                )
                return {"status": "provider_outcome_unknown", "message_id": message_id}
            if (
                existing_db_log.status == SendStatus.CLAIMED
                and age < CAMPAIGN_SEND_LEASE
            ):
                return {"status": "send_in_progress", "message_id": message_id}
            if existing_db_log.status == SendStatus.FAILED and not (
                existing_db_log.error_message or ""
            ).startswith("not_sent:"):
                return {"status": "send_not_retryable", "message_id": message_id}

        # Load lead and enforce DNC before any send attempt
        lead = None
        if lead_id:
            lead = db.query(Lead).filter(Lead.id == UUID(lead_id)).first()
            if lead and (
                lead.do_not_contact
                or lead.is_do_not_contact
                or lead.unsubscribed_at is not None
            ):
                logger.warning("Blocked send to DNC lead %s", lead.id)
                if existing_db_log:
                    existing_db_log.status = SendStatus.FAILED
                    existing_db_log.error_message = "not_sent:lead_suppressed"
                    existing_db_log.failed_at = datetime.utcnow()
                    existing_db_log.retry_count = self.request.retries
                    db.commit()
                return {"status": "blocked_lead_suppressed", "message_id": message_id}

        user_uuid = UUID(user_id)
        if existing_db_log is None and sending_log_id:
            existing_db_log = (
                db.query(SendingLog)
                .filter(SendingLog.id == UUID(sending_log_id), SendingLog.user_id == user_uuid)
                .with_for_update()
                .first()
            )

        # Create sending log if it doesn't exist
        providers = db.query(EmailProviderSettings).filter(
            EmailProviderSettings.user_id == user_uuid,
        ).all()
        if not providers:
            if existing_db_log:
                existing_db_log.status = SendStatus.FAILED
                existing_db_log.error_message = "email_provider_not_configured"
                existing_db_log.failed_at = datetime.utcnow()
                db.commit()
            RedisService.clear_sent_message(message_id)
            return {
                "status": ProviderOutcome.PRE_REQUEST_FAILURE.value,
                "reason": "email_provider_not_configured",
                "message_id": message_id,
            }
        if len(providers) != 1:
            if existing_db_log:
                existing_db_log.status = SendStatus.FAILED
                existing_db_log.error_message = "email_provider_configuration_ambiguous"
                existing_db_log.failed_at = datetime.utcnow()
                db.commit()
            RedisService.clear_sent_message(message_id)
            return {
                "status": ProviderOutcome.PRE_REQUEST_FAILURE.value,
                "reason": "email_provider_configuration_ambiguous",
                "message_id": message_id,
            }
        provider = providers[0]

        if not lock_user_daily_send_capacity(
            db,
            user_uuid,
            now=datetime.utcnow(),
            exclude_sending_log_id=(
                existing_db_log.id if existing_db_log else None
            ),
        ):
            RedisService.clear_sent_message(message_id)
            return {"status": "quota_exceeded", "message_id": message_id}

        now = datetime.utcnow()
        if existing_db_log:
            log = existing_db_log
        else:
            log = SendingLog(
                user_id=user_uuid,
                lead_id=UUID(lead_id) if lead_id else None,
                campaign_id=UUID(campaign_id) if campaign_id else None,
                provider_settings_id=provider.id,
                step_index=step_index,
                provider_type=provider.provider_type.value,
                to_email=to_email,
                subject=subject,
                body=body,
                message_id=message_id,
                status=SendStatus.CLAIMED,
                retry_count=self.request.retries,
                created_at=now,
            )
            db.add(log)

        log.status = SendStatus.CLAIMED
        log.error_message = None
        log.failed_at = None
        log.created_at = now
        log.retry_count = self.request.retries
        log.provider_settings_id = provider.id
        log.provider_type = provider.provider_type.value
        if campaign_id and log.campaign_id is None:
            log.campaign_id = UUID(campaign_id)
        if step_index is not None and log.step_index is None:
            log.step_index = step_index
        db.commit()
        db.refresh(log)

        log.status = SendStatus.SENDING
        log.created_at = datetime.utcnow()
        log.retry_count += 1
        db.commit()
        db.close()

        try:
            time.sleep(random.randint(30, 90))
            custom_args = {
                "prosario_provider_settings_id": str(provider.id),
                "prosario_sending_log_id": str(log.id),
                "prosario_user_id": str(user_id),
            }
            if lead:
                custom_args["prosario_lead_id"] = str(lead.id)
                if lead.org_id is not None:
                    custom_args["prosario_org_id"] = str(lead.org_id)
            send_result = send_email(
                provider_settings=provider,
                to_email=to_email,
                subject=subject,
                body=body,
                in_reply_to=in_reply_to,
                references=references,
                custom_args=custom_args,
            )
        except ProviderSendError as exc:
            _record_standalone_send_outcome(
                sending_log_id=log.id,
                outcome=exc.outcome,
                error=exc,
            )
            if exc.outcome != ProviderOutcome.AMBIGUOUS:
                RedisService.clear_sent_message(message_id)
                if exc.retryable and self.request.retries < self.max_retries:
                    raise
            return {
                "status": (
                    "provider_outcome_unknown"
                    if exc.outcome == ProviderOutcome.AMBIGUOUS
                    else exc.outcome.value
                ),
                "message_id": message_id,
            }
        except Exception as exc:
            unexpected = ProviderSendError(
                ProviderOutcome.AMBIGUOUS,
                f"Unexpected provider outcome: {exc}",
            )
            _record_standalone_send_outcome(
                sending_log_id=log.id,
                outcome=ProviderOutcome.AMBIGUOUS,
                error=unexpected,
            )
            logger.exception(
                "Unexpected provider outcome for message_id=%s",
                message_id,
            )
            return {"status": "provider_outcome_unknown", "message_id": message_id}

        if isinstance(send_result, EmailSendResult):
            accepted_result = send_result
        else:
            accepted_result = EmailSendResult(rfc_message_id=send_result)

        if not _record_standalone_send_outcome(
            sending_log_id=log.id,
            outcome=ProviderOutcome.ACCEPTED,
            send_result=accepted_result,
        ):
            _record_standalone_send_outcome(
                sending_log_id=log.id,
                outcome=ProviderOutcome.AMBIGUOUS,
                error=ProviderSendError(
                    ProviderOutcome.AMBIGUOUS,
                    "Provider accepted but sending-log commit failed",
                ),
            )
            return {"status": "provider_outcome_unknown", "message_id": message_id}

        return {"status": "sent", "message_id": log.message_id}

    except Exception as e:
        # Dead-letter style terminal marking when retries are exhausted
        if campaign_send is False and self.request.retries >= self.max_retries and message_id:
            try:
                log = db.query(SendingLog).filter(SendingLog.message_id == message_id).first()
                if log:
                    log.status = SendStatus.FAILED
                    log.error_message = f"Retries exhausted: {str(e)}"
                    log.retry_count = self.request.retries
                    log.failed_at = datetime.utcnow()
                    db.commit()
            except Exception:
                db.rollback()
        logger.error("Email task error: %s", str(e))
        raise
    finally:
        if db:
            db.close()
