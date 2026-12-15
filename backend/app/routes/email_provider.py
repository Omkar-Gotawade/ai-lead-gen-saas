"""Email provider configuration routes."""
from typing import Optional
from datetime import datetime
from uuid import uuid4
import logging
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.models.user import User
from app.models.email_provider import EmailProviderSettings, ProviderType
from app.models.sending_log import SendingLog, SendStatus
from app.schemas.email import (
    EmailProviderConnectRequest,
    EmailProviderResponse,
    EmailTestRequest
)
from app.services.auth import get_current_user
from app.services.crypto_service import encrypt_value
from app.services.email_sender import (
    EmailSendResult,
    ProviderOutcome,
    ProviderSendError,
    send_email,
)
from app.services.campaign_guard import lock_user_daily_send_capacity
from app.services.rate_limiter import enforce_rate_limit
from app.services.validation import normalize_email

router = APIRouter()
logger = logging.getLogger(__name__)


def _persist_test_send_outcome(
    sending_log_id,
    *,
    accepted: bool,
    provider_result: Optional[EmailSendResult] = None,
    error_message: Optional[str] = None,
    ambiguous: bool = False,
) -> bool:
    outcome_db = SessionLocal()
    try:
        sending_log = outcome_db.query(SendingLog).filter(
            SendingLog.id == sending_log_id
        ).with_for_update().first()
        if not sending_log:
            return False

        if accepted:
            if sending_log.status not in (
                SendStatus.SENDING,
                SendStatus.AMBIGUOUS,
                SendStatus.SENT,
            ):
                return False
            sending_log.status = SendStatus.SENT
            sending_log.sent_at = sending_log.sent_at or datetime.utcnow()
            sending_log.error_message = None
            sending_log.failed_at = None
            if provider_result:
                sending_log.provider_message_id = provider_result.rfc_message_id
                sending_log.provider_request_id = provider_result.provider_request_id
        else:
            if sending_log.status != SendStatus.SENDING:
                return False
            sending_log.status = (
                SendStatus.AMBIGUOUS if ambiguous else SendStatus.FAILED
            )
            sending_log.error_message = (error_message or "Provider send failed")[:1000]
            sending_log.failed_at = datetime.utcnow()

        outcome_db.commit()
        return True
    except Exception:
        outcome_db.rollback()
        raise
    finally:
        outcome_db.close()


@router.post("/email-providers", response_model=EmailProviderResponse)
@router.post("/email-provider/connect", response_model=EmailProviderResponse)
async def connect_email_provider(
    request: EmailProviderConnectRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Connect or update email provider configuration.
    
    Args:
        request: Email provider connection details
        current_user: Authenticated user
        db: Database session
        
    Returns:
        Email provider configuration (without sensitive data)
    """
    # Check if user already has a provider configured
    existing = db.query(EmailProviderSettings).filter(
        EmailProviderSettings.user_id == current_user.id
    ).first()
    
    if existing:
        # Update existing
        provider = existing
    else:
        # Create new
        provider = EmailProviderSettings(user_id=current_user.id)
        db.add(provider)
    
    # Set basic fields
    from_name = (request.from_name or "").strip()
    if not from_name:
        raise HTTPException(status_code=400, detail="From name is required")
    provider.provider_type = ProviderType(request.provider_type)
    provider.from_name = from_name
    provider.from_email = str(request.from_email).strip()
    
    # Set provider-specific fields with encryption
    if request.provider_type == "smtp":
        smtp_host = (request.smtp_host or "").strip()
        smtp_username = (request.smtp_username or "").strip() or provider.from_email
        smtp_port = request.smtp_port
        if not smtp_host or not smtp_port or not smtp_username:
            raise HTTPException(
                status_code=400,
                detail="SMTP requires host, port, and username"
            )
        if smtp_port < 1 or smtp_port > 65535:
            raise HTTPException(
                status_code=400,
                detail="SMTP port must be between 1 and 65535"
            )

        if request.smtp_password is not None and request.smtp_password != "":
            provider.smtp_password_encrypted = encrypt_value(request.smtp_password)
        elif not (
            existing
            and existing.provider_type == ProviderType.SMTP
            and existing.smtp_password_encrypted
        ):
            raise HTTPException(
                status_code=400,
                detail="SMTP requires host, port, username, and password"
            )

        provider.smtp_host = smtp_host
        provider.smtp_port = smtp_port
        provider.smtp_username = smtp_username
        provider.use_tls = request.use_tls if request.use_tls is not None else True
        provider.use_ssl = request.use_ssl if request.use_ssl is not None else False
        provider.sendgrid_webhook_public_key = None
        
    elif request.provider_type == "sendgrid":
        if request.sendgrid_api_key is not None and request.sendgrid_api_key.strip() != "":
            provider.sendgrid_api_key_encrypted = encrypt_value(request.sendgrid_api_key.strip())
        elif not (
            existing
            and existing.provider_type == ProviderType.SENDGRID
            and existing.sendgrid_api_key_encrypted
        ):
            raise HTTPException(
                status_code=400,
                detail="SendGrid requires API key"
            )
        if request.sendgrid_webhook_public_key and request.sendgrid_webhook_public_key.strip():
            provider.sendgrid_webhook_public_key = request.sendgrid_webhook_public_key.strip()
    
    else:
        raise HTTPException(
            status_code=400,
            detail="Invalid provider type. Must be 'smtp' or 'sendgrid'"
        )
    
    db.commit()
    db.refresh(provider)
    try:
        from app.services.onboarding_service import note_mailbox_connected
        note_mailbox_connected(db, current_user.id)
    except Exception:
        pass

    return EmailProviderResponse(
        id=provider.id,
        provider_type=provider.provider_type.value,
        from_name=provider.from_name,
        from_email=provider.from_email,
        smtp_host=provider.smtp_host if provider.provider_type == ProviderType.SMTP else None,
        smtp_port=provider.smtp_port if provider.provider_type == ProviderType.SMTP else None,
        smtp_username=provider.smtp_username if provider.provider_type == ProviderType.SMTP else None,
        configured=True
    )


@router.get("/email-provider/me", response_model=Optional[EmailProviderResponse])
async def get_email_provider(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get the authenticated user's email provider configuration.
    
    Args:
        current_user: Authenticated user
        db: Database session
        
    Returns:
        Email provider configuration (without sensitive data)
    """
    # First try to get user's own provider
    provider = db.query(EmailProviderSettings).filter(
        EmailProviderSettings.user_id == current_user.id
    ).first()
    
    # If user doesn't have one, return None/null (don't throw 404)
    if not provider:
        return None
    
    return EmailProviderResponse(
        id=provider.id,
        provider_type=provider.provider_type.value,
        from_name=provider.from_name,
        from_email=provider.from_email,
        smtp_host=provider.smtp_host if provider.provider_type == ProviderType.SMTP else None,
        smtp_port=provider.smtp_port if provider.provider_type == ProviderType.SMTP else None,
        smtp_username=provider.smtp_username if provider.provider_type == ProviderType.SMTP else None,
        configured=True
    )


@router.post("/email-provider/test")
async def test_email_provider(
    request: EmailTestRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Send a test email using the authenticated user's configured provider.
    
    Args:
        request: Test email request
        current_user: Authenticated user
        db: Database session
        
    Returns:
        Success message
    """
    db.expire_on_commit = False
    enforce_rate_limit("email_provider_test", str(current_user.id))

    target_email = current_user.email
    if request.to_email and normalize_email(str(request.to_email)) != normalize_email(target_email):
        raise HTTPException(
            status_code=403,
            detail="Test emails can only be sent to your authenticated account email.",
        )

    # Never use another user's provider credentials for a test send.
    providers = db.query(EmailProviderSettings).filter(
        EmailProviderSettings.user_id == current_user.id
    ).all()
    
    if not providers:
        raise HTTPException(
            status_code=404,
            detail="Email provider not configured. Please configure one first."
        )
    if len(providers) != 1:
        raise HTTPException(
            status_code=409,
            detail="Email provider configuration is ambiguous.",
        )
    provider = providers[0]

    now = datetime.utcnow()
    if not lock_user_daily_send_capacity(db, current_user.id, now=now):
        raise HTTPException(status_code=429, detail="Daily send limit reached")

    sending_log = SendingLog(
        user_id=current_user.id,
        provider_settings_id=provider.id,
        provider_type=provider.provider_type.value,
        to_email=target_email,
        subject=request.subject,
        body=request.body,
        message_id=f"provider-test:{uuid4()}",
        status=SendStatus.CLAIMED,
        created_at=now,
    )
    db.add(sending_log)
    db.commit()
    db.refresh(sending_log)

    sending_log.status = SendStatus.SENDING
    sending_log.created_at = datetime.utcnow()
    db.commit()
    sending_log_id = sending_log.id
    provider_id = provider.id
    db.close()

    try:
        result = send_email(
            provider_settings=provider,
            to_email=target_email,
            subject=request.subject,
            body=request.body,
            custom_args={
                "prosario_provider_settings_id": str(provider_id),
                "prosario_sending_log_id": str(sending_log_id),
                "prosario_user_id": str(current_user.id),
            },
        )
    except ProviderSendError as exc:
        _persist_test_send_outcome(
            sending_log_id,
            accepted=False,
            ambiguous=exc.outcome == ProviderOutcome.AMBIGUOUS,
            error_message=(
                f"provider_outcome_unknown: {exc}"
                if exc.outcome == ProviderOutcome.AMBIGUOUS
                else f"not_sent:{exc.outcome.value}: {exc}"
            ),
        )
        if exc.outcome == ProviderOutcome.AMBIGUOUS:
            raise HTTPException(
                status_code=502,
                detail="Provider outcome is ambiguous; this test was not automatically retried.",
            ) from exc
        raise HTTPException(
            status_code=502,
            detail=f"Provider did not accept the test email ({exc.outcome.value}).",
        ) from exc
    except Exception as exc:
        _persist_test_send_outcome(
            sending_log_id,
            accepted=False,
            ambiguous=True,
            error_message=f"provider_outcome_unknown: {exc}",
        )
        raise HTTPException(
            status_code=502,
            detail="Provider outcome is ambiguous; this test was not automatically retried.",
        ) from exc

    if isinstance(result, EmailSendResult):
        send_result = result
    else:
        send_result = EmailSendResult(rfc_message_id=result)
    try:
        if not _persist_test_send_outcome(
            sending_log_id,
            accepted=True,
            provider_result=send_result,
        ):
            raise RuntimeError("Sending log changed before acceptance was recorded")
    except Exception as exc:
        try:
            _persist_test_send_outcome(
                sending_log_id,
                accepted=False,
                ambiguous=True,
                error_message="provider_outcome_unknown: accepted but commit failed",
            )
        except Exception:
            logger.exception(
                "Could not persist ambiguous provider-test outcome for log=%s",
                sending_log_id,
            )
        raise HTTPException(
            status_code=502,
            detail="Provider accepted the test, but its outcome could not be recorded.",
        ) from exc

    return {"success": True, "message": "Test email accepted by provider"}


@router.delete("/email-provider/me")
async def delete_email_provider(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Delete/disconnect email provider configuration.
    
    Args:
        current_user: Authenticated user
        db: Database session
        
    Returns:
        Success message
    """
    provider = db.query(EmailProviderSettings).filter(
        EmailProviderSettings.user_id == current_user.id
    ).first()
    
    if not provider:
        raise HTTPException(
            status_code=404,
            detail="No email provider configured"
        )
    
    db.delete(provider)
    db.commit()
    
    return {"success": True, "message": "Email provider disconnected successfully"}
