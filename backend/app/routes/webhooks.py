"""Webhook endpoints for receiving email events."""
from fastapi import APIRouter, Depends, HTTPException, Header, Request
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import Optional, List, Dict, Any
import binascii
import json
import logging
from datetime import datetime
from uuid import UUID

from app.database import get_db
from app.models.email_provider import EmailProviderSettings, ProviderType
from app.models.inbound_event import InboundEvent
from app.models.lead import Lead
from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
from app.models.sending_log import SendingLog, SendStatus
from app.models.user import User
from app.services.auth import get_current_user
from app.services.webhook_parser import (
    extract_email_address,
    parse_gmail_event,
    parse_sendgrid_event,
    sendgrid_custom_args,
)
from app.services.audit_logger import AuditLogger
from app.services.campaign_step_finalizer import (
    enqueue_finalized_campaign_step,
    finalize_campaign_step,
)
from app.config import settings

router = APIRouter()
logger = logging.getLogger(__name__)


def _uuid_or_none(value: Any) -> Optional[UUID]:
    try:
        return UUID(str(value)) if value else None
    except (TypeError, ValueError, AttributeError):
        return None


def verify_sendgrid_signature(
    payload: bytes,
    signature: Optional[str],
    timestamp: Optional[str],
    public_key: Optional[str],
) -> bool:
    """Verify a Signed Event Webhook using its account's ECDSA public key."""
    if not signature or not timestamp or not public_key:
        return False
    key = public_key.strip()
    key = key.replace("-----BEGIN PUBLIC KEY-----", "")
    key = key.replace("-----END PUBLIC KEY-----", "").strip()
    try:
        from sendgrid.helpers.eventwebhook import EventWebhook

        verifier = EventWebhook(public_key=key)
        return verifier.verify_signature(
            payload.decode("utf-8"),
            signature,
            timestamp,
        )
    except (ValueError, TypeError, binascii.Error):
        logger.warning("Could not parse SendGrid webhook signature or public key")
        return False


def _find_sendgrid_sending_logs(
    db: Session,
    *,
    provider_settings_id: UUID,
    user_id: UUID,
    to_email: Optional[str],
    sending_log_id: Optional[UUID],
    lead_id: Optional[UUID],
    rfc_message_id: Optional[str],
    sendgrid_message_id: Optional[str],
) -> List[SendingLog]:
    query = db.query(SendingLog).filter(
        SendingLog.provider_settings_id == provider_settings_id,
        SendingLog.user_id == user_id,
        SendingLog.provider_type == ProviderType.SENDGRID.value,
    )
    if to_email:
        query = query.filter(SendingLog.to_email.ilike(to_email))
    if lead_id:
        query = query.filter(SendingLog.lead_id == lead_id)
    if sending_log_id:
        query = query.filter(SendingLog.id == sending_log_id)
    else:
        identifiers = []
        if rfc_message_id:
            identifiers.append(SendingLog.provider_message_id == rfc_message_id)
            identifiers.append(SendingLog.message_id == rfc_message_id)
        if sendgrid_message_id:
            identifiers.append(
                SendingLog.provider_event_message_id == sendgrid_message_id
            )
        if not identifiers:
            return []
        query = query.filter(or_(*identifiers))
    return query.all()


async def process_webhook_event(
    provider: str,
    event_data: Dict[str, Any],
    org_id: str,
    db: Session,
    *,
    provider_settings_id: Optional[UUID] = None,
    trusted: bool = True,
):
    """
    Process a parsed webhook event.
    
    This function:
    1. Saves the event to inbound_events table
    2. Matches to leads and campaign_leads
    3. Updates statuses (replied, bounced, etc.)
    4. Logs the event in sending_logs
    
    Args:
        provider: Email provider name
        event_data: Parsed event data
        org_id: Organization ID
        db: Database session
    """
    raw_data = event_data.raw_data if isinstance(event_data.raw_data, dict) else {}
    custom_args = sendgrid_custom_args(raw_data)
    to_email = extract_email_address(event_data.to_email)
    from_email = extract_email_address(event_data.from_email)
    search_email = (
        from_email
        if event_data.event_type in ("reply", "inbound")
        else to_email
    )
    provider_settings = None
    event_org_id = _uuid_or_none(custom_args.get("prosario_org_id"))
    if provider_settings_id is not None:
        provider_settings = db.query(EmailProviderSettings).filter(
            EmailProviderSettings.id == provider_settings_id,
            EmailProviderSettings.provider_type == ProviderType.SENDGRID,
        ).one_or_none()
        claimed_provider_id = _uuid_or_none(
            custom_args.get("prosario_provider_settings_id")
        )
        claimed_user_id = _uuid_or_none(custom_args.get("prosario_user_id"))
        trusted = bool(
            trusted
            and provider_settings
            and claimed_provider_id == provider_settings_id
            and claimed_user_id == provider_settings.user_id
        )
        if not event_org_id and provider_settings:
            event_org_id = provider_settings.user_id
    if event_org_id is None:
        event_org_id = _uuid_or_none(org_id)
    if event_org_id is None:
        event_org_id = _uuid_or_none(settings.DEFAULT_ORG_ID)
    if event_org_id is None:
        raise ValueError("Webhook event has no valid organization identity")

    inbound_event = InboundEvent(
        org_id=event_org_id,
        provider=provider,
        provider_settings_id=provider_settings_id,
        provider_event_id=getattr(event_data, "event_id", None),
        event_type=event_data.event_type,
        provider_payload=raw_data,
        parsed_from=event_data.from_email,
        parsed_to=event_data.to_email,
        parsed_subject=getattr(event_data, "subject", None),
        parsed_body_text=getattr(event_data, "body_text", None),
        parsed_message_id=event_data.message_id,
        parsed_sendgrid_message_id=getattr(
            event_data, "sendgrid_message_id", None
        ),
        parsed_in_reply_to=getattr(event_data, "in_reply_to", None),
        processed="pending",
    )
    if provider_settings_id and inbound_event.provider_event_id:
        duplicate = db.query(InboundEvent).filter(
            InboundEvent.provider_settings_id == provider_settings_id,
            InboundEvent.provider_event_id == inbound_event.provider_event_id,
        ).one_or_none()
        if duplicate:
            return {"status": "duplicate"}
    db.add(inbound_event)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        logger.info(
            "Ignoring duplicate SendGrid event %s for provider %s",
            inbound_event.provider_event_id,
            provider_settings_id,
        )
        return {"status": "duplicate"}

    try:
        if not trusted:
            inbound_event.processed = "failed"
            inbound_event.processing_error = (
                "Unverified provider account or tenant correlation"
            )
            db.commit()
            return {"status": "unverified"}

        lead_id = _uuid_or_none(custom_args.get("prosario_lead_id"))
        lead_query = db.query(Lead)
        if lead_id is not None:
            lead_query = lead_query.filter(Lead.id == lead_id)
        elif search_email:
            lead_query = lead_query.filter(
                Lead.email.ilike(search_email),
                Lead.org_id == event_org_id,
            )
        else:
            lead_query = None
        lead = (
            lead_query.with_for_update().first()
            if lead_query is not None
            else None
        )
        if lead and (
            (search_email and lead.email.casefold() != search_email.casefold())
            or (
                custom_args.get("prosario_org_id")
                and lead.org_id != _uuid_or_none(
                    custom_args.get("prosario_org_id")
                )
            )
        ):
            lead = None

        now = event_data.timestamp or datetime.utcnow()
        event_type = event_data.event_type
        stop_reason = None
        if event_type in ("reply", "inbound") and lead:
            active_campaign_leads = db.query(CampaignLead).filter(
                CampaignLead.lead_id == lead.id,
                CampaignLead.status.in_([
                    CampaignLeadStatus.PENDING.value,
                    CampaignLeadStatus.QUEUED.value,
                    CampaignLeadStatus.PROCESSING.value,
                    CampaignLeadStatus.AWAITING_REVIEW.value,
                    CampaignLeadStatus.IN_PROGRESS.value,
                ]),
                CampaignLead.replied_at.is_(None),
            ).with_for_update().all()
            for campaign_lead in active_campaign_leads:
                campaign_lead.replied_at = now
                campaign_lead.reply_message_id = event_data.message_id
                if campaign_lead.stop_reason is None:
                    campaign_lead.stop_reason = "reply_received"
                campaign_lead.status = CampaignLeadStatus.STOPPED.value
                campaign_lead.next_run_at = None
        elif event_type in ("unsubscribe", "group_unsubscribe") and lead:
            if lead.unsubscribed_at is None:
                lead.unsubscribed_at = now
            stop_reason = "unsubscribed"
        elif event_type in ("bounce", "failed", "spam", "spam_report") and lead:
            old_dnc = lead.do_not_contact or lead.is_do_not_contact
            reason = (
                "spam_complaint"
                if event_type in ("spam", "spam_report")
                else "bounce"
            )
            lead.do_not_contact = True
            lead.is_do_not_contact = True
            lead.bounce_reason = raw_data.get("reason", reason)
            lead.bounced_at = now if reason == "bounce" else lead.bounced_at
            lead.dnc_reason = reason
            lead.dnc_at = now
            stop_reason = reason
            if not old_dnc:
                AuditLogger.log_dnc_change(
                    db=db,
                    lead_id=lead.id,
                    user_id=None,
                    old_value=False,
                    new_value=True,
                    reason=f"Email provider webhook: {reason}",
                )

        if lead and stop_reason:
            active_campaign_leads = db.query(CampaignLead).filter(
                CampaignLead.lead_id == lead.id,
                CampaignLead.status.in_([
                    CampaignLeadStatus.PENDING.value,
                    CampaignLeadStatus.QUEUED.value,
                    CampaignLeadStatus.PROCESSING.value,
                    CampaignLeadStatus.AWAITING_REVIEW.value,
                    CampaignLeadStatus.IN_PROGRESS.value,
                ]),
            ).with_for_update().all()
            for campaign_lead in active_campaign_leads:
                campaign_lead.status = CampaignLeadStatus.STOPPED.value
                if campaign_lead.stop_reason is None:
                    campaign_lead.stop_reason = stop_reason
                campaign_lead.next_run_at = None

        finalization = None
        sending_log = None
        correlation_error = None
        if provider == "sendgrid" and provider_settings and trusted:
            candidates = _find_sendgrid_sending_logs(
                db,
                provider_settings_id=provider_settings.id,
                user_id=provider_settings.user_id,
                to_email=to_email,
                sending_log_id=_uuid_or_none(
                    custom_args.get("prosario_sending_log_id")
                ),
                lead_id=_uuid_or_none(custom_args.get("prosario_lead_id")),
                rfc_message_id=event_data.message_id,
                sendgrid_message_id=getattr(
                    event_data, "sendgrid_message_id", None
                ),
            )
            if len(candidates) == 1:
                sending_log = candidates[0]
            elif len(candidates) > 1:
                correlation_error = "Ambiguous sending-log correlation"
            elif event_type in ("delivered", "processed"):
                correlation_error = "No matching sending log"

        if (
            sending_log
            and event_type in ("delivered", "processed")
        ):
            if sending_log.campaign_lead_id:
                finalization = finalize_campaign_step(
                    db,
                    sending_log_id=sending_log.id,
                    finalized_at=event_data.timestamp,
                    rfc_message_id=event_data.message_id,
                    sendgrid_message_id=getattr(
                        event_data, "sendgrid_message_id", None
                    ),
                    provider_settings_id=provider_settings.id,
                )
                if not finalization.recorded:
                    correlation_error = (
                        "Sending log failed campaign ownership validation"
                    )
            else:
                sending_log = db.query(SendingLog).filter(
                    SendingLog.id == sending_log.id
                ).with_for_update().first()
                if sending_log.status != SendStatus.FAILED:
                    if sending_log.status != SendStatus.SENT:
                        sending_log.status = SendStatus.SENT
                        sending_log.sent_at = event_data.timestamp or datetime.utcnow()
                        sending_log.error_message = None
                        sending_log.failed_at = None
                    if event_data.message_id and not sending_log.provider_message_id:
                        sending_log.provider_message_id = event_data.message_id
                    sendgrid_message_id = getattr(
                        event_data, "sendgrid_message_id", None
                    )
                    if (
                        sendgrid_message_id
                        and not sending_log.provider_event_message_id
                    ):
                        sending_log.provider_event_message_id = sendgrid_message_id
            if event_type == "delivered" and sending_log.status == SendStatus.SENT:
                sending_log.delivered_at = (
                    sending_log.delivered_at or event_data.timestamp or datetime.utcnow()
                )
        elif sending_log and event_type in (
            "bounce",
            "failed",
            "spam",
            "spam_report",
        ):
            sending_log = db.query(SendingLog).filter(
                SendingLog.id == sending_log.id
            ).with_for_update().first()
            if event_type == "bounce":
                if sending_log.campaign_lead_id and sending_log.status in (
                    SendStatus.SENDING,
                    SendStatus.AMBIGUOUS,
                ):
                    finalization = finalize_campaign_step(
                        db,
                        sending_log_id=sending_log.id,
                        finalized_at=event_data.timestamp,
                        rfc_message_id=event_data.message_id,
                        sendgrid_message_id=getattr(
                            event_data, "sendgrid_message_id", None
                        ),
                        provider_settings_id=provider_settings.id,
                    )
                    if not finalization.recorded:
                        correlation_error = (
                            "Sending log failed campaign ownership validation"
                        )
                elif sending_log.status in (
                    SendStatus.SENDING,
                    SendStatus.AMBIGUOUS,
                ):
                    sending_log.status = SendStatus.SENT
                    sending_log.sent_at = (
                        sending_log.sent_at or event_data.timestamp or datetime.utcnow()
                    )
                    sending_log.error_message = None
                    sending_log.failed_at = None
                sending_log.bounced_at = (
                    sending_log.bounced_at or event_data.timestamp or datetime.utcnow()
                )
            elif sending_log.status not in (
                SendStatus.SENT,
                SendStatus.AMBIGUOUS,
            ):
                sending_log.status = SendStatus.FAILED
                sending_log.error_message = str(raw_data)[:1000]
                sending_log.failed_at = now

        if correlation_error:
            inbound_event.processed = "failed"
            inbound_event.processing_error = correlation_error
        else:
            inbound_event.processed = "processed"
        inbound_event.processed_at = datetime.utcnow()
        db.commit()

        if finalization and finalization.advanced:
            try:
                enqueue_finalized_campaign_step(
                    campaign_lead_id=sending_log.campaign_lead_id,
                    step_index=sending_log.step_index,
                    result=finalization,
                )
            except Exception:
                logger.exception(
                    "Could not enqueue webhook-finalized campaign step; Beat will recover"
                )
        logger.info(
            "Processed %s event for %s",
            event_type,
            search_email or to_email or "unknown recipient",
        )
        return {"status": inbound_event.processed}
    except Exception:
        db.rollback()
        logger.exception("Error processing webhook event")
        raise


@router.post("/webhooks/sendgrid")
async def sendgrid_webhook(
    request: Request,
    db: Session = Depends(get_db),
    signature: Optional[str] = Header(None, alias="X-Twilio-Email-Event-Webhook-Signature"),
    timestamp: Optional[str] = Header(None, alias="X-Twilio-Email-Event-Webhook-Timestamp")
):
    """Receive signed SendGrid Event Webhook events."""
    try:
        body = await request.body()
        payload = json.loads(body)
        raw_events = payload if isinstance(payload, list) else [payload]
        provider_ids = {
            _uuid_or_none(
                sendgrid_custom_args(raw_event).get(
                    "prosario_provider_settings_id"
                )
            )
            for raw_event in raw_events
            if isinstance(raw_event, dict)
        }
        provider_ids.discard(None)
        if len(provider_ids) != 1:
            raise HTTPException(
                status_code=401,
                detail="Webhook payload must identify exactly one configured provider account",
            )
        provider_settings_id = next(iter(provider_ids))
        provider = db.query(EmailProviderSettings).filter(
            EmailProviderSettings.id == provider_settings_id,
            EmailProviderSettings.provider_type == ProviderType.SENDGRID,
        ).one_or_none()
        if not provider or not provider.sendgrid_webhook_public_key:
            raise HTTPException(
                status_code=401,
                detail="SendGrid webhook account or verification key is not configured",
            )
        if not verify_sendgrid_signature(
            body,
            signature,
            timestamp,
            provider.sendgrid_webhook_public_key,
        ):
            raise HTTPException(status_code=401, detail="Invalid webhook signature")

        processed_count = 0
        for raw_event in raw_events:
            if not isinstance(raw_event, dict):
                continue
            events = parse_sendgrid_event(raw_event)
            for event in events:
                custom_args = sendgrid_custom_args(raw_event)
                event_provider_id = _uuid_or_none(
                    custom_args.get("prosario_provider_settings_id")
                )
                await process_webhook_event(
                    "sendgrid",
                    event,
                    _uuid_or_none(custom_args.get("prosario_org_id"))
                    or provider.user_id,
                    db,
                    provider_settings_id=provider_settings_id,
                    trusted=event_provider_id == provider_settings_id,
                )
                processed_count += 1
        return {"status": "ok", "events_received": processed_count}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error handling SendGrid webhook: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Could not process webhook events") from e


@router.post("/webhooks/email-events")
async def generic_email_events_webhook(
    request: Request,
    db: Session = Depends(get_db)
):
    """Retain unsigned legacy event payloads without applying tenant mutations."""
    try:
        payload = await request.json()
        events = parse_sendgrid_event(payload)

        for event in events:
            await process_webhook_event(
                "generic",
                event,
                settings.DEFAULT_ORG_ID,
                db,
                trusted=False,
            )

        return {"status": "ok", "events_received": len(events)}
    except Exception as e:
        logger.error(f"Error handling generic email-events webhook: {e}", exc_info=True)
        return {"status": "error", "message": str(e)}


@router.post("/webhooks/gmail")
async def gmail_webhook(
    request: Request,
    db: Session = Depends(get_db),
    webhook_secret: Optional[str] = Header(None, alias="X-Webhook-Secret")
):
    """
    Receive Gmail webhook events.
    
    For testing/development, this accepts a simple JSON payload.
    In production, this would handle Gmail Push notifications.
    """
    try:
        # Verify webhook secret
        if not settings.WEBHOOK_SECRET:
            logger.warning("WEBHOOK_SECRET not configured - skipping verification")
        elif webhook_secret != settings.WEBHOOK_SECRET:
            raise HTTPException(status_code=401, detail="Invalid webhook secret")
        
        # Parse payload
        payload = await request.json()
        
        # Parse events
        events = parse_gmail_event(payload)
        
        # Store each event
        for event in events:
            org_id = payload.get('org_id') or settings.DEFAULT_ORG_ID
            await process_webhook_event(
                'gmail',
                event,
                org_id,
                db,
            )
        
        return {"status": "ok", "events_received": len(events)}
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error handling Gmail webhook: {e}", exc_info=True)
        return {"status": "error", "message": str(e)}


@router.get("/webhooks/test")
async def test_webhook_setup():
    """Test endpoint to verify webhook configuration."""
    return {
        "status": "ok",
        "sendgrid_webhook_verification": "per-account ECDSA public key",
        "gmail_configured": bool(settings.WEBHOOK_SECRET),
        "message": "Webhook endpoints are ready"
    }


@router.post("/webhooks/create-sample-events")
async def create_sample_events(db: Session = Depends(get_db)):
    """Create sample webhook events for testing the UI."""
    try:
        # Use default org ID from settings
        default_org_id = settings.DEFAULT_ORG_ID

        sample_campaign_lead = db.query(CampaignLead, Lead).join(
            Lead, CampaignLead.lead_id == Lead.id
        ).filter(
            Lead.org_id == default_org_id
        ).first()

        reply_seed = None
        if sample_campaign_lead:
            campaign_lead, lead = sample_campaign_lead
            reply_seed = {
                "event_type": "reply",
                "provider": "sendgrid",
                "parsed_from": lead.email,
                "parsed_to": "sales@yourdomain.com",
                "parsed_subject": f"Re: {lead.first_name} follow-up",
                "parsed_message_id": "test-reply-001",
                "parsed_in_reply_to": "test-msg-002",
                "lead_id": str(lead.id),
                "campaign_lead_id": str(campaign_lead.id),
            }
        
        sample_events = [
            {
                "event_type": "delivered",
                "provider": "sendgrid",
                "parsed_from": "noreply@yourdomain.com",
                "parsed_to": "test@example.com",
                "parsed_subject": "Test Campaign Email",
                "parsed_message_id": "test-msg-001",
            },
            {
                "event_type": "open",
                "provider": "sendgrid",
                "parsed_from": "noreply@yourdomain.com",
                "parsed_to": "test@example.com",
                "parsed_subject": "Test Campaign Email",
                "parsed_message_id": "test-msg-001",
            },
            {
                "event_type": "click",
                "provider": "sendgrid",
                "parsed_from": "noreply@yourdomain.com",
                "parsed_to": "test@example.com",
                "parsed_subject": "Test Campaign Email",
                "parsed_message_id": "test-msg-001",
            },
            {
                "event_type": "delivered",
                "provider": "sendgrid",
                "parsed_from": "sales@yourdomain.com",
                "parsed_to": "prospect@company.com",
                "parsed_subject": "Re: Partnership Opportunity",
                "parsed_message_id": "test-msg-002",
            },
            {
                "event_type": "bounce",
                "provider": "sendgrid",
                "parsed_from": "sales@yourdomain.com",
                "parsed_to": "invalid@nonexistent.com",
                "parsed_subject": "Follow up email",
                "parsed_message_id": "test-msg-003",
            },
        ]

        if reply_seed:
            sample_events.append(reply_seed)
        
        created_events = []
        for event_data in sample_events:
            event = InboundEvent(
                org_id=default_org_id,
                event_type=event_data["event_type"],
                provider=event_data["provider"],
                parsed_from=event_data["parsed_from"],
                parsed_to=event_data["parsed_to"],
                parsed_subject=event_data["parsed_subject"],
                parsed_message_id=event_data["parsed_message_id"],
                provider_payload=event_data,
                processed="processed",
                created_at=datetime.utcnow()
            )
            db.add(event)
            created_events.append(event_data)

            if event_data["event_type"] == "reply" and sample_campaign_lead:
                campaign_lead, lead = sample_campaign_lead
                campaign_lead.replied_at = datetime.utcnow()
                campaign_lead.reply_message_id = event_data["parsed_message_id"]
                campaign_lead.stop_reason = "reply_received"
                campaign_lead.status = CampaignLeadStatus.STOPPED.value
        
        db.commit()
        
        logger.info(f"Created {len(created_events)} sample webhook events")
        return {
            "status": "success",
            "message": f"Created {len(created_events)} sample webhook events",
            "events": created_events
        }
    except Exception as e:
        db.rollback()
        logger.error(f"Error creating sample events: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/webhooks/events")
async def get_webhook_events(
    limit: int = 100,
    event_type: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get recent email events including sent emails and webhook events.
    
    Args:
        limit: Maximum number of events to return
        event_type: Filter by event type (accepted, pending, ambiguous, failed, reply,
            bounce, delivered, spam, open)
        db: Database session
        
    Returns:
        Combined list of sending logs and webhook events
    """
    try:
        events_list = []
        
        # Get sending logs (emails sent from campaigns)
        send_filters = {"sent", "accepted", "failed", "ambiguous", "pending"}
        if not event_type or event_type == "all" or event_type in send_filters:
            sending_query = db.query(SendingLog).filter(
                SendingLog.user_id == current_user.id
            ).order_by(SendingLog.created_at.desc())
            
            # Apply filter before limiting
            if event_type in ("sent", "accepted"):
                sending_query = sending_query.filter(
                    SendingLog.status == SendStatus.SENT
                )
            elif event_type == "failed":
                sending_query = sending_query.filter(
                    SendingLog.status == SendStatus.FAILED
                )
            elif event_type == "ambiguous":
                sending_query = sending_query.filter(
                    SendingLog.status == SendStatus.AMBIGUOUS
                )
            elif event_type == "pending":
                sending_query = sending_query.filter(
                    SendingLog.status.in_(
                        [SendStatus.QUEUED, SendStatus.CLAIMED, SendStatus.SENDING]
                    )
                )
            
            sending_logs = sending_query.limit(limit).all()
            
            for log in sending_logs:
                status = log.status.value
                events_list.append({
                    "id": str(log.id),
                    "event_type": (
                        "pending"
                        if status in ("queued", "claimed", "sending")
                        else status
                    ),
                    "send_status": status,
                    "provider": log.provider_type or "unknown",
                    "parsed_from": "You",
                    "parsed_to": log.to_email,
                    "parsed_subject": log.subject,
                    "created_at": log.created_at.isoformat(),
                    "source": "outbound"
                })
        
        # Get webhook events (inbound: replies, bounces, opens, clicks)
        if not event_type or event_type not in send_filters:
            webhook_query = db.query(InboundEvent).filter(
                or_(
                    InboundEvent.org_id == current_user.id,
                    InboundEvent.provider_settings_id.in_(
                        db.query(EmailProviderSettings.id).filter(
                            EmailProviderSettings.user_id == current_user.id
                        )
                    ),
                )
            ).order_by(InboundEvent.created_at.desc())
            
            if event_type and event_type != 'all':
                webhook_query = webhook_query.filter(InboundEvent.event_type == event_type)
            
            webhook_events = webhook_query.limit(limit).all()
            
            for event in webhook_events:
                events_list.append({
                    "id": str(event.id),
                    "event_type": event.event_type,
                    "provider": event.provider,
                    "parsed_from": event.parsed_from,
                    "parsed_to": event.parsed_to,
                    "parsed_subject": event.parsed_subject,
                    "created_at": event.created_at.isoformat(),
                    "source": "inbound"
                })
        
        # Sort all events by created_at (most recent first)
        events_list.sort(key=lambda x: x["created_at"], reverse=True)
        
        # Limit to requested number
        events_list = events_list[:limit]
        
        return {
            "events": events_list,
            "total": len(events_list)
        }
    except Exception as e:
        logger.error(f"Error fetching webhook events: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/webhooks/sendgrid/activity")
async def get_sendgrid_activity(
    limit: int = 100,
    query: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Fetch email activity directly from SendGrid API.
    
    Uses SendGrid's Email Activity Feed API to get real-time email events.
    """
    try:
        from app.models.email_provider import EmailProviderSettings, ProviderType
        from app.services.crypto_service import decrypt_value
        from sendgrid import SendGridAPIClient
        import json
        
        # Get SendGrid provider settings
        providers = db.query(EmailProviderSettings).filter(
            EmailProviderSettings.user_id == current_user.id,
            EmailProviderSettings.provider_type == ProviderType.SENDGRID,
        ).all()
        
        if not providers:
            raise HTTPException(status_code=404, detail="SendGrid not configured")
        if len(providers) != 1:
            raise HTTPException(
                status_code=409,
                detail="SendGrid provider configuration is ambiguous",
            )
        provider = providers[0]
        
        # Decrypt API key
        api_key = decrypt_value(provider.sendgrid_api_key_encrypted)
        
        # Initialize SendGrid client
        sg = SendGridAPIClient(api_key)
        
        # Build query parameters
        query_params = {
            "limit": min(limit, 1000)  # SendGrid max is 1000
        }
        
        if query:
            query_params["query"] = query
        
        # Fetch email activity using correct Email Activity Feed API endpoint
        # The correct endpoint is /v3/messages (Email Activity Feed)
        response = sg.client.messages.get(query_params=query_params)
        
        if response.status_code == 200:
            data = json.loads(response.body)
            messages = data.get('messages', [])
            
            logger.info(f"SendGrid API response: {len(messages)} messages retrieved")
            
            # Transform SendGrid format to our format
            events_list = []
            for msg in messages:
                events_list.append({
                    "id": msg.get('msg_id'),
                    "event_type": msg.get('status', 'unknown'),
                    "provider": "sendgrid",
                    "parsed_from": msg.get('from_email'),
                    "parsed_to": msg.get('to_email'),
                    "parsed_subject": msg.get('subject'),
                    "created_at": msg.get('last_event_time'),
                    "opens_count": msg.get('opens_count', 0),
                    "clicks_count": msg.get('clicks_count', 0),
                    "source": "sendgrid_api"
                })
            
            return {
                "events": events_list,
                "total": len(events_list)
            }
        else:
            raise HTTPException(
                status_code=response.status_code,
                detail=f"SendGrid API error: {response.body}"
            )
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching SendGrid activity: {e}", exc_info=True)
        # Return empty results instead of error so UI still works
        return {
            "events": [],
            "total": 0,
            "error": str(e)
        }
