"""Idempotently finalize accepted campaign email steps."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.campaign import Campaign, CampaignStatus
from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
from app.models.email_provider import EmailProviderSettings
from app.models.lead import Lead
from app.models.sending_log import SendStatus, SendingLog
from app.models.sequence_step import SequenceStep


@dataclass(frozen=True)
class CampaignStepFinalization:
    recorded: bool
    advanced: bool = False
    next_run_at: Optional[datetime] = None


def finalize_campaign_step(
    db: Session,
    *,
    sending_log_id: UUID,
    finalized_at: Optional[datetime] = None,
    rfc_message_id: Optional[str] = None,
    provider_request_id: Optional[str] = None,
    sendgrid_message_id: Optional[str] = None,
    provider_settings_id: Optional[UUID] = None,
) -> CampaignStepFinalization:
    """Record provider acceptance and advance an enrollment at most once."""
    reference = db.query(SendingLog).filter(
        SendingLog.id == sending_log_id
    ).first()
    if (
        not reference
        or not reference.campaign_lead_id
        or not reference.lead_id
        or reference.step_index is None
        or not reference.campaign_id
    ):
        return CampaignStepFinalization(recorded=False)

    lead = db.query(Lead).filter(
        Lead.id == reference.lead_id
    ).with_for_update().first()
    campaign_lead = db.query(CampaignLead).filter(
        CampaignLead.id == reference.campaign_lead_id
    ).with_for_update().first()
    campaign = db.query(Campaign).filter(
        Campaign.id == reference.campaign_id
    ).with_for_update().first()
    sending_log = db.query(SendingLog).filter(
        SendingLog.id == sending_log_id
    ).with_for_update().first()

    if not lead or not campaign_lead or not campaign or not sending_log:
        return CampaignStepFinalization(recorded=False)
    if (
        sending_log.user_id != campaign.user_id
        or sending_log.campaign_id != campaign.id
        or campaign_lead.campaign_id != campaign.id
        or sending_log.campaign_lead_id != campaign_lead.id
        or sending_log.lead_id != lead.id
        or campaign_lead.lead_id != lead.id
        or lead.email.casefold() != sending_log.to_email.casefold()
        or (
            provider_settings_id is not None
            and sending_log.provider_settings_id != provider_settings_id
        )
    ):
        return CampaignStepFinalization(recorded=False)
    if provider_settings_id is not None:
        provider = db.query(EmailProviderSettings).filter(
            EmailProviderSettings.id == provider_settings_id
        ).first()
        if not provider or provider.user_id != sending_log.user_id:
            return CampaignStepFinalization(recorded=False)
    if sending_log.status not in (
        SendStatus.SENDING,
        SendStatus.AMBIGUOUS,
        SendStatus.SENT,
    ):
        return CampaignStepFinalization(recorded=False)

    now = datetime.utcnow()
    sent_at = finalized_at or now
    if sending_log.status != SendStatus.SENT:
        sending_log.status = SendStatus.SENT
        sending_log.sent_at = sent_at
        sending_log.error_message = None
        sending_log.failed_at = None
    elif sending_log.sent_at is None:
        sending_log.sent_at = sent_at

    if rfc_message_id and not sending_log.provider_message_id:
        sending_log.provider_message_id = rfc_message_id
    if provider_request_id and not sending_log.provider_request_id:
        sending_log.provider_request_id = provider_request_id
    if sendgrid_message_id and not sending_log.provider_event_message_id:
        sending_log.provider_event_message_id = sendgrid_message_id

    step_index = sending_log.step_index
    if campaign_lead.last_step_index >= step_index:
        return CampaignStepFinalization(recorded=True)
    if campaign_lead.last_step_index != step_index - 1:
        return CampaignStepFinalization(recorded=True)

    campaign_lead.last_step_index = step_index
    campaign_lead.current_step_index = step_index
    campaign_lead.last_sent_at = sent_at
    campaign_lead.updated_at = now

    ambiguous_stop = (
        campaign_lead.status == CampaignLeadStatus.STOPPED.value
        and campaign_lead.stop_reason == "provider_outcome_unknown"
    )
    terminal_stop = (
        campaign_lead.status == CampaignLeadStatus.STOPPED.value
        and not ambiguous_stop
    )
    suppressed = bool(
        lead.do_not_contact
        or lead.is_do_not_contact
        or lead.unsubscribed_at is not None
    )
    if terminal_stop or campaign_lead.status == CampaignLeadStatus.COMPLETED.value:
        return CampaignStepFinalization(recorded=True, advanced=True)
    if campaign_lead.replied_at is not None or suppressed:
        campaign_lead.status = CampaignLeadStatus.STOPPED.value
        if campaign_lead.stop_reason is None:
            campaign_lead.stop_reason = (
                "unsubscribed"
                if lead.unsubscribed_at is not None
                else "do_not_contact"
            )
        campaign_lead.next_run_at = None
        campaign_lead.updated_at = now
        return CampaignStepFinalization(recorded=True, advanced=True)

    next_step = db.query(SequenceStep).filter(
        SequenceStep.campaign_id == campaign.id,
        SequenceStep.step_index == step_index + 1,
    ).first()

    if campaign.status == CampaignStatus.COMPLETED:
        campaign_lead.status = CampaignLeadStatus.COMPLETED.value
        campaign_lead.next_run_at = None
        return CampaignStepFinalization(recorded=True, advanced=True)
    if not next_step:
        campaign_lead.status = CampaignLeadStatus.COMPLETED.value
        campaign_lead.next_run_at = None
        return CampaignStepFinalization(recorded=True, advanced=True)

    if ambiguous_stop:
        campaign_lead.stop_reason = None
    campaign_lead.status = CampaignLeadStatus.IN_PROGRESS.value
    next_run_at = sent_at + timedelta(days=next_step.delay_days)
    campaign_lead.next_run_at = next_run_at
    return CampaignStepFinalization(
        recorded=True,
        advanced=True,
        next_run_at=next_run_at,
    )


def enqueue_finalized_campaign_step(
    *,
    campaign_lead_id: UUID,
    step_index: int,
    result: CampaignStepFinalization,
) -> None:
    if not result.advanced or result.next_run_at is None:
        return
    from app.workers.campaign_worker import run_sequence_step

    run_sequence_step.apply_async(
        args=[str(campaign_lead_id), step_index + 1],
        eta=result.next_run_at,
        task_id=f"campaign-lead-{campaign_lead_id}-step-{step_index + 1}",
    )
