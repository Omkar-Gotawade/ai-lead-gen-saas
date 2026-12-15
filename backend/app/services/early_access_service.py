"""Service layer for Early Access applications, invitation tokens, and account activation."""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import logging
import secrets
from typing import Optional, Tuple
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.early_access import EarlyAccessApplication
from app.models.email_provider import EmailProviderSettings
from app.models.org_quota import OrgQuota
from app.models.user import User
from app.services.auth import AuthService
from app.services.email_sender import ProviderSendError, send_email
from app.services.validation import normalize_email, sanitize_text

logger = logging.getLogger(__name__)

_DEFAULT_ORG_EMAIL_LIMIT = 500
_ALLOWED_STATUS_FILTERS = {"pending", "approved", "rejected", "activated"}


def hash_invite_token(raw_token: str) -> str:
    """Return a SHA-256 hex digest of a raw invitation token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _build_invite_url(raw_token: str) -> str:
    base = (settings.FRONTEND_URL or "http://localhost:5173").rstrip("/")
    return f"{base}/accept-invite?token={raw_token}"


def _is_production_env() -> bool:
    return (settings.ENVIRONMENT or "development").strip().lower() == "production"


def _deliver_invite_email(
    db: Session,
    admin_user: User,
    recipient_email: str,
    recipient_name: str,
    invite_url: str,
    expires_hours: int,
) -> Tuple[str, Optional[str]]:
    """
    Deliver the early-access invitation using configured email provider in production,
    or return a dev-only preview link in non-production without logging raw tokens.
    """
    if not _is_production_env():
        return "dev_preview", invite_url

    provider = (
        db.query(EmailProviderSettings)
        .filter(EmailProviderSettings.user_id == admin_user.id)
        .order_by(EmailProviderSettings.created_at.desc())
        .first()
    )
    if not provider:
        logger.warning(
            "Early access invite email not sent for application approval by admin %s: no active email provider",
            admin_user.id,
        )
        return "delivery_unavailable", None

    subject = "Your Prosario Early Access Invitation"
    body = (
        f"Hi {recipient_name},\n\n"
        "Your Prosario early access request has been approved.\n\n"
        f"Activate your account using this single-use link (expires in {expires_hours} hours):\n"
        f"{invite_url}\n\n"
        "If you did not request access to Prosario, you can ignore this email.\n"
    )
    try:
        send_email(
            provider_settings=provider,
            to_email=recipient_email,
            subject=subject,
            body=body,
        )
        return "sent", None
    except ProviderSendError as exc:
        cause_name = type(exc.__cause__).__name__ if exc.__cause__ else "none"
        logger.warning(
            "Early access invite email delivery failed for admin %s (outcome=%s, cause=%s, retryable=%s)",
            admin_user.id,
            exc.outcome.value,
            cause_name,
            exc.retryable,
        )
        return "delivery_failed", None
    except Exception as exc:
        logger.warning(
            "Early access invite email delivery failed for admin %s (error_type=%s)",
            admin_user.id,
            type(exc).__name__,
        )
        return "delivery_failed", None


def submit_early_access_application(
    db: Session,
    *,
    email: str,
    full_name: str,
    company_name: Optional[str] = None,
    role: Optional[str] = None,
    use_case: Optional[str] = None,
) -> Tuple[EarlyAccessApplication, str]:
    """Create a pending early-access application, preventing duplicates and existing users."""
    normalized_email = normalize_email(email)
    if not normalized_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Valid email address is required.",
        )

    existing_user = db.query(User.id).filter(User.email == normalized_email).first()
    existing_app = (
        db.query(EarlyAccessApplication.id)
        .filter(EarlyAccessApplication.email == normalized_email)
        .first()
    )
    if existing_user or existing_app:
        # Uniform response avoids leaking whether an arbitrary email is a registered user.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An early access application or account for this email already exists.",
        )

    cleaned_name = sanitize_text(full_name, max_len=255)
    if not cleaned_name or len(cleaned_name) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Full name must be at least 2 characters.",
        )

    status_token = secrets.token_urlsafe(24)
    application = EarlyAccessApplication(
        email=normalized_email,
        full_name=cleaned_name,
        company_name=sanitize_text(company_name, max_len=255),
        role=sanitize_text(role, max_len=120),
        use_case=sanitize_text(use_case, max_len=2000),
        status="pending",
        status_token_hash=hash_invite_token(status_token),
    )
    db.add(application)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An early access application or account for this email already exists.",
        )
    db.refresh(application)
    logger.info("Early access application %s submitted", application.id)
    return application, status_token


def get_public_application_status(db: Session, token: str) -> Tuple[bool, str, str]:
    """Return minimal status information using the opaque status verification token."""
    cleaned_token = (token or "").strip()
    if len(cleaned_token) < 16:
        return False, "not_found", "No early access application found for this token."

    token_hash = hash_invite_token(cleaned_token)
    app_row = (
        db.query(EarlyAccessApplication.status)
        .filter(EarlyAccessApplication.status_token_hash == token_hash)
        .first()
    )
    if not app_row:
        return False, "not_found", "No early access application found for this token."

    app_status = app_row[0]
    messages = {
        "pending": "Your application is pending admin review.",
        "approved": "Your application has been approved. Check your invitation details to activate your account.",
        "rejected": "Your application was not approved at this time.",
        "activated": "Your early access account has already been activated. Please sign in.",
    }
    return True, app_status, messages.get(app_status, "Application status retrieved.")


def list_applications_for_admin(
    db: Session,
    *,
    status_filter: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
) -> Tuple[list[EarlyAccessApplication], int]:
    """List paginated early-access applications for admin review."""
    query = db.query(EarlyAccessApplication)
    if status_filter:
        normalized_status = status_filter.strip().lower()
        if normalized_status not in _ALLOWED_STATUS_FILTERS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid status filter.",
            )
        query = query.filter(EarlyAccessApplication.status == normalized_status)

    total = query.count()
    items = (
        query.order_by(EarlyAccessApplication.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return items, total


def approve_application(
    db: Session,
    *,
    application_id: UUID,
    admin_user: User,
) -> Tuple[EarlyAccessApplication, str, Optional[str]]:
    """
    Transactionally approve a pending early-access application and issue a single-use
    invitation token (storing only its SHA-256 hash).
    """
    app_row = (
        db.query(EarlyAccessApplication)
        .filter(EarlyAccessApplication.id == application_id)
        .with_for_update()
        .first()
    )
    if not app_row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Early access application not found.",
        )

    if app_row.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot approve application with status '{app_row.status}'. Only pending applications can be approved.",
        )

    existing_user = db.query(User.id).filter(User.email == app_row.email).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user account with this email already exists.",
        )

    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_invite_token(raw_token)
    expires_hours = max(1, int(settings.EARLY_ACCESS_INVITE_EXPIRE_HOURS))

    app_row.status = "approved"
    app_row.reviewed_by = admin_user.id
    app_row.reviewed_at = datetime.utcnow()
    app_row.rejection_reason = None
    app_row.invite_token_hash = token_hash
    app_row.invite_expires_at = datetime.utcnow() + timedelta(hours=expires_hours)

    db.commit()
    db.refresh(app_row)

    invite_url = _build_invite_url(raw_token)
    delivery_status, dev_invite_link = _deliver_invite_email(
        db=db,
        admin_user=admin_user,
        recipient_email=app_row.email,
        recipient_name=app_row.full_name,
        invite_url=invite_url,
        expires_hours=expires_hours,
    )
    app_row.invite_delivery_status = delivery_status
    db.commit()
    db.refresh(app_row)

    logger.info(
        "Early access application %s approved by admin %s (delivery=%s)",
        app_row.id,
        admin_user.id,
        delivery_status,
    )
    return app_row, delivery_status, dev_invite_link


def resend_application_invite(
    db: Session,
    *,
    application_id: UUID,
    admin_user: User,
) -> Tuple[EarlyAccessApplication, str, Optional[str]]:
    """
    Safely rotate and re-deliver an invitation for an approved, unactivated application
    without ever allowing multiple valid invitations simultaneously.
    """
    app_row = (
        db.query(EarlyAccessApplication)
        .filter(EarlyAccessApplication.id == application_id)
        .with_for_update()
        .first()
    )
    if not app_row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Early access application not found.",
        )
    if app_row.status != "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot resend invite for application with status '{app_row.status}'.",
        )

    raw_token = secrets.token_urlsafe(32)
    expires_hours = max(1, int(settings.EARLY_ACCESS_INVITE_EXPIRE_HOURS))
    app_row.invite_token_hash = hash_invite_token(raw_token)
    app_row.invite_expires_at = datetime.utcnow() + timedelta(hours=expires_hours)
    db.commit()

    invite_url = _build_invite_url(raw_token)
    delivery_status, dev_invite_link = _deliver_invite_email(
        db=db,
        admin_user=admin_user,
        recipient_email=app_row.email,
        recipient_name=app_row.full_name,
        invite_url=invite_url,
        expires_hours=expires_hours,
    )
    app_row.invite_delivery_status = delivery_status
    db.commit()
    db.refresh(app_row)

    logger.info(
        "Early access invite rotated and resent for application %s by admin %s (delivery=%s)",
        app_row.id,
        admin_user.id,
        delivery_status,
    )
    return app_row, delivery_status, dev_invite_link


def reject_application(
    db: Session,
    *,
    application_id: UUID,
    admin_user: User,
    rejection_reason: Optional[str] = None,
) -> EarlyAccessApplication:
    """Transactionally reject a pending early-access application."""
    app_row = (
        db.query(EarlyAccessApplication)
        .filter(EarlyAccessApplication.id == application_id)
        .with_for_update()
        .first()
    )
    if not app_row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Early access application not found.",
        )

    if app_row.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot reject application with status '{app_row.status}'. Only pending applications can be rejected.",
        )

    app_row.status = "rejected"
    app_row.reviewed_by = admin_user.id
    app_row.reviewed_at = datetime.utcnow()
    app_row.rejection_reason = sanitize_text(rejection_reason, max_len=1000)
    app_row.invite_token_hash = None
    app_row.invite_expires_at = None

    db.commit()
    db.refresh(app_row)

    logger.info(
        "Early access application %s rejected by admin %s",
        app_row.id,
        admin_user.id,
    )
    return app_row


def accept_early_access_invite(
    db: Session,
    *,
    raw_token: str,
    password: str,
    password_confirm: str,
) -> dict:
    """
    Validate a single-use invitation token, lock the application row, create User (role='user')
    and default OrgQuota atomically, mark application activated, and issue auth tokens.
    """
    if password != password_confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Passwords do not match.",
        )
    if len(password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters.",
        )

    token_hash = hash_invite_token(raw_token.strip())
    app_row = (
        db.query(EarlyAccessApplication)
        .filter(EarlyAccessApplication.invite_token_hash == token_hash)
        .with_for_update()
        .first()
    )
    if not app_row:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or already used invitation token.",
        )

    if app_row.status != "approved":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation token is no longer valid.",
        )

    if app_row.invite_expires_at is None or app_row.invite_expires_at < datetime.utcnow():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation token has expired.",
        )

    existing_user = db.query(User.id).filter(User.email == app_row.email).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    auth_service = AuthService(db)
    user = User(
        email=app_row.email,
        hashed_password=auth_service.get_password_hash(password),
        full_name=sanitize_text(app_row.full_name, max_len=255),
        role="user",
        is_active=True,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    now_utc = datetime.utcnow()
    quota = OrgQuota(
        org_id=user.id,
        emails_sent_this_period=0,
        period_start=now_utc.date(),
        email_limit_per_period=settings.DEFAULT_DAILY_EMAIL_LIMIT,
        period_type="daily",
        max_active_campaigns=settings.DEFAULT_MAX_ACTIVE_CAMPAIGNS,
        max_stored_leads=settings.DEFAULT_MAX_STORED_LEADS,
        max_sequence_steps=settings.DEFAULT_MAX_SEQUENCE_STEPS,
        monthly_discovery_limit=settings.DEFAULT_MONTHLY_DISCOVERY_LIMIT,
        discovery_used_this_month=0,
        discovery_reserved_this_month=0,
        discovery_period_start=now_utc.date().replace(day=1),
        daily_ai_generation_limit=settings.DEFAULT_DAILY_AI_GENERATION_LIMIT,
        ai_generations_today=0,
        ai_reserved_today=0,
        ai_period_start=now_utc.date(),
    )
    db.add(quota)

    app_row.status = "activated"
    app_row.user_id = user.id
    app_row.invite_token_hash = None
    app_row.invite_expires_at = None

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Account activation conflict. Please try again or contact support.",
        )

    db.refresh(user)
    logger.info("Early access application %s activated for user %s", app_row.id, user.id)

    access_token = auth_service.create_access_token(data={"sub": user.email})
    refresh_token = auth_service.create_refresh_token(data={"sub": user.email})
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "user_id": str(user.id),
    }
