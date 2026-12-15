"""Centralized, database-backed, atomic quota enforcement service."""
from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.campaign import Campaign, CampaignStatus
from app.models.lead import Lead
from app.models.lead_discovery_job import LeadDiscoveryJob
from app.models.org_quota import OrgQuota
from app.models.sequence_step import SequenceStep
from app.models.user import User

logger = logging.getLogger(__name__)


class QuotaExceededError(Exception):
    """Raised when an organization exceeds a configured resource quota."""

    def __init__(
        self,
        message: str,
        *,
        resource: str = "emails_per_day",
        used: int = 0,
        limit: int = 0,
        remaining: int = 0,
        reset_at: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.resource = resource
        self.used = used
        self.limit = limit
        self.remaining = max(0, remaining)
        self.reset_at = reset_at

    def to_detail(self) -> dict:
        return {
            "error": "quota_exceeded",
            "resource": self.resource,
            "message": str(self),
            "used": self.used,
            "limit": self.limit,
            "remaining": self.remaining,
            "reset_at": self.reset_at,
        }


def raise_quota_http_error(exc: QuotaExceededError) -> None:
    """Convert a QuotaExceededError into a structured HTTP 429 response."""
    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=exc.to_detail(),
    ) from exc


def _utc_now(now: Optional[datetime] = None) -> datetime:
    return now or datetime.utcnow()


def _new_default_org_quota(org_id: UUID, now: Optional[datetime] = None) -> OrgQuota:
    ts = _utc_now(now)
    return OrgQuota(
        org_id=org_id,
        emails_sent_this_period=0,
        period_start=ts.date(),
        email_limit_per_period=settings.DEFAULT_DAILY_EMAIL_LIMIT,
        period_type="daily",
        max_active_campaigns=settings.DEFAULT_MAX_ACTIVE_CAMPAIGNS,
        max_stored_leads=settings.DEFAULT_MAX_STORED_LEADS,
        max_sequence_steps=settings.DEFAULT_MAX_SEQUENCE_STEPS,
        monthly_discovery_limit=settings.DEFAULT_MONTHLY_DISCOVERY_LIMIT,
        discovery_used_this_month=0,
        discovery_reserved_this_month=0,
        discovery_period_start=ts.date().replace(day=1),
        daily_ai_generation_limit=settings.DEFAULT_DAILY_AI_GENERATION_LIMIT,
        ai_generations_today=0,
        ai_reserved_today=0,
        ai_period_start=ts.date(),
    )


def lock_org_quota(db: Session, org_id: UUID, *, now: Optional[datetime] = None) -> OrgQuota:
    """
    Lock and return the OrgQuota row for `org_id` using SELECT ... FOR UPDATE.
    Creates a default row inside a savepoint if absent without committing the caller's transaction.
    """
    quota = db.query(OrgQuota).filter(OrgQuota.org_id == org_id).with_for_update().first()
    if quota:
        return quota

    try:
        with db.begin_nested():
            quota = _new_default_org_quota(org_id, now=now)
            db.add(quota)
            db.flush()
        return db.query(OrgQuota).filter(OrgQuota.org_id == org_id).with_for_update().one()
    except IntegrityError:
        return db.query(OrgQuota).filter(OrgQuota.org_id == org_id).with_for_update().one()


def get_or_create_quota(db: Session, org_id: UUID) -> OrgQuota:
    """Get or create quota record for organization (commits if newly created)."""
    quota = db.query(OrgQuota).filter(OrgQuota.org_id == org_id).with_for_update().first()
    if not quota:
        quota = _new_default_org_quota(org_id)
        db.add(quota)
        try:
            db.commit()
            db.refresh(quota)
        except IntegrityError:
            db.rollback()
            quota = db.query(OrgQuota).filter(OrgQuota.org_id == org_id).with_for_update().one()
    return quota


def _reset_email_period_if_needed(quota: OrgQuota, now: Optional[datetime] = None) -> bool:
    ts = _utc_now(now)
    period_days = {"daily": 1, "weekly": 7, "monthly": 30}.get(quota.period_type, 1)
    period_start = datetime.combine(quota.period_start, datetime.min.time())
    period_end = period_start + timedelta(days=period_days)
    if ts >= period_end:
        quota.emails_sent_this_period = 0
        quota.period_start = ts.date()
        return True
    return False


def _reset_discovery_period_if_needed(quota: OrgQuota, now: Optional[datetime] = None) -> bool:
    month_start = _utc_now(now).date().replace(day=1)
    if quota.discovery_period_start < month_start:
        quota.discovery_used_this_month = 0
        quota.discovery_reserved_this_month = 0
        quota.discovery_period_start = month_start
        return True
    return False


def _reset_ai_period_if_needed(quota: OrgQuota, now: Optional[datetime] = None) -> bool:
    today = _utc_now(now).date()
    if quota.ai_period_start < today:
        quota.ai_generations_today = 0
        quota.ai_reserved_today = 0
        quota.ai_period_start = today
        return True
    return False


def check_and_reset_quota(db: Session, org_id: UUID) -> OrgQuota:
    """Check if email quota period has expired and reset if needed."""
    quota = lock_org_quota(db, org_id)
    if _reset_email_period_if_needed(quota):
        db.flush()
    return quota


def effective_daily_email_limit(db: Session, user_id: UUID, quota: Optional[OrgQuota] = None) -> int:
    """Return min(strict_safe_mode_daily_cap, OrgQuota.email_limit_per_period)."""
    from app.services.campaign_guard import strict_safe_mode_daily_cap

    safe_cap = strict_safe_mode_daily_cap(db, user_id)
    if quota is None:
        quota = db.query(OrgQuota).filter(OrgQuota.org_id == user_id).first()
    org_limit = quota.email_limit_per_period if quota is not None else settings.DEFAULT_DAILY_EMAIL_LIMIT
    return max(0, min(safe_cap, org_limit))


def reserve_email_send_capacity(
    db: Session,
    user_id: UUID,
    *,
    count: int = 1,
    now: Optional[datetime] = None,
    exclude_sending_log_id: Optional[UUID] = None,
) -> dict:
    """
    Atomically lock User + OrgQuota and verify daily email capacity against
    min(strict_safe_mode_daily_cap, OrgQuota.email_limit_per_period), accounting
    for SENT, AMBIGUOUS, CLAIMED, and SENDING states.
    """
    from app.services.campaign_guard import user_daily_send_usage_count

    user = db.query(User).filter(User.id == user_id).with_for_update().first()
    if not user:
        raise QuotaExceededError("User account not found.", resource="emails_per_day")

    quota = lock_org_quota(db, user_id, now=now)
    _reset_email_period_if_needed(quota, now=now)

    used = user_daily_send_usage_count(
        db,
        user_id,
        now=now,
        exclude_sending_log_id=exclude_sending_log_id,
    )
    limit = effective_daily_email_limit(db, user_id, quota)
    remaining = max(0, limit - used)

    if used + count > limit:
        raise QuotaExceededError(
            f"Daily email sending limit reached ({used}/{limit}). Next reset at midnight UTC.",
            resource="emails_per_day",
            used=used,
            limit=limit,
            remaining=remaining,
            reset_at="midnight UTC",
        )

    return {"used": used, "limit": limit, "remaining": remaining}


def check_quota_available(db: Session, org_id: UUID, emails_to_send: int = 1) -> bool:
    """Check if organization has email quota available."""
    try:
        reserve_email_send_capacity(db, org_id, count=emails_to_send)
        return True
    except QuotaExceededError:
        return False


def enforce_quota(db: Session, org_id: UUID, emails_to_send: int = 1) -> OrgQuota:
    """Legacy wrapper that enforces unified atomic email capacity."""
    reserve_email_send_capacity(db, org_id, count=emails_to_send)
    return lock_org_quota(db, org_id)


def increment_quota_usage(db: Session, org_id: UUID, emails_sent: int = 1) -> OrgQuota:
    """Increment email quota usage counter safely."""
    quota = lock_org_quota(db, org_id)
    _reset_email_period_if_needed(quota)
    quota.emails_sent_this_period += max(0, emails_sent)
    db.commit()
    db.refresh(quota)
    return quota


def enforce_active_campaign_quota(
    db: Session,
    org_id: UUID,
    *,
    excluding_campaign_id: Optional[UUID] = None,
) -> OrgQuota:
    """Atomically lock OrgQuota and enforce max_active_campaigns."""
    quota = lock_org_quota(db, org_id)
    query = db.query(func.count(Campaign.id)).filter(
        Campaign.user_id == org_id,
        Campaign.status == CampaignStatus.ACTIVE,
    )
    if excluding_campaign_id is not None:
        query = query.filter(Campaign.id != excluding_campaign_id)
    active_count = query.scalar() or 0
    limit = quota.max_active_campaigns
    if active_count >= limit:
        raise QuotaExceededError(
            f"Active campaign limit reached ({active_count}/{limit}). Pause or complete an active campaign first.",
            resource="active_campaigns",
            used=active_count,
            limit=limit,
            remaining=0,
        )
    return quota


def reserve_stored_lead_capacity(
    db: Session,
    org_id: UUID,
    requested_new_leads: int,
    *,
    allow_partial: bool = False,
) -> tuple[int, OrgQuota]:
    """
    Atomically lock OrgQuota and verify stored lead capacity.
    Returns (admitted_count, quota).
    """
    quota = lock_org_quota(db, org_id)
    current_count = db.query(func.count(Lead.id)).filter(Lead.org_id == org_id).scalar() or 0
    limit = quota.max_stored_leads
    remaining = max(0, limit - current_count)

    if requested_new_leads <= 0:
        return 0, quota

    if not allow_partial and requested_new_leads > remaining:
        raise QuotaExceededError(
            f"Stored lead limit reached ({current_count}/{limit}).",
            resource="stored_leads",
            used=current_count,
            limit=limit,
            remaining=remaining,
        )

    return min(requested_new_leads, remaining), quota


def reserve_discovery_quota(
    db: Session,
    org_id: UUID,
    requested_count: int,
    *,
    now: Optional[datetime] = None,
) -> int:
    """Atomically reserve monthly lead-discovery capacity for a new job."""
    quota = lock_org_quota(db, org_id, now=now)
    _reset_discovery_period_if_needed(quota, now=now)

    used_plus_reserved = quota.discovery_used_this_month + quota.discovery_reserved_this_month
    limit = quota.monthly_discovery_limit
    remaining = max(0, limit - used_plus_reserved)

    if requested_count <= 0:
        return 0

    if used_plus_reserved + requested_count > limit:
        raise QuotaExceededError(
            f"Monthly lead discovery limit exceeded ({used_plus_reserved}/{limit} used or reserved, {remaining} remaining).",
            resource="monthly_discovery",
            used=used_plus_reserved,
            limit=limit,
            remaining=remaining,
            reset_at="1st of next UTC month",
        )

    quota.discovery_reserved_this_month += requested_count
    db.flush()
    return requested_count


def settle_discovery_quota(
    db: Session,
    job_id: UUID,
    actual_leads_created: int,
    *,
    failed: bool = False,
    now: Optional[datetime] = None,
) -> None:
    """
    Idempotently release a job's discovery reservation and commit actual discovered leads.
    Safe under retries and concurrent calls via row locking on LeadDiscoveryJob and OrgQuota.
    """
    job = db.query(LeadDiscoveryJob).filter(LeadDiscoveryJob.id == job_id).with_for_update().first()
    if not job or job.quota_settled:
        return

    org_id = job.org_id or job.user_id
    if org_id:
        quota = lock_org_quota(db, org_id, now=now)
        _reset_discovery_period_if_needed(quota, now=now)
        reserved = max(0, job.quota_reserved or 0)
        quota.discovery_reserved_this_month = max(0, quota.discovery_reserved_this_month - reserved)
        if not failed and actual_leads_created > 0:
            quota.discovery_used_this_month += max(0, actual_leads_created)

    job.quota_settled = True
    db.flush()


def reconcile_stale_discovery_reservations(
    db: Session,
    *,
    stale_after_minutes: int = 60,
    now: Optional[datetime] = None,
) -> int:
    """
    Recover discovery quota reservations stranded by crashed workers whose jobs
    remain in 'pending' or 'running' past `stale_after_minutes`.
    """
    ts = _utc_now(now)
    cutoff = ts - timedelta(minutes=max(1, stale_after_minutes))
    stale_jobs = (
        db.query(LeadDiscoveryJob)
        .filter(
            LeadDiscoveryJob.status.in_(["pending", "running"]),
            LeadDiscoveryJob.quota_settled.is_(False),
            LeadDiscoveryJob.created_at < cutoff,
        )
        .with_for_update(skip_locked=True)
        .all()
    )
    recovered = 0
    for job in stale_jobs:
        job.status = "failed"
        job.error_message = "Recovered stale discovery job after worker interruption"
        job.completed_at = ts
        settle_discovery_quota(db, job.id, 0, failed=True, now=ts)
        recovered += 1
    if recovered:
        db.flush()
    return recovered


def enforce_sequence_step_quota(
    db: Session,
    org_id: UUID,
    campaign_id: UUID,
    *,
    steps_to_add: int = 1,
) -> OrgQuota:
    """Atomically lock OrgQuota and enforce max_sequence_steps per campaign."""
    quota = lock_org_quota(db, org_id)
    current_steps = (
        db.query(func.count(SequenceStep.id))
        .filter(SequenceStep.campaign_id == campaign_id)
        .scalar()
        or 0
    )
    limit = quota.max_sequence_steps
    if current_steps + steps_to_add > limit:
        raise QuotaExceededError(
            f"Campaign sequence step limit reached ({current_steps}/{limit} steps).",
            resource="sequence_steps",
            used=current_steps,
            limit=limit,
            remaining=max(0, limit - current_steps),
        )
    return quota


def reserve_ai_generation_quota(
    db: Session,
    org_id: UUID,
    count: int = 1,
    *,
    now: Optional[datetime] = None,
) -> OrgQuota:
    """
    Atomically lock OrgQuota, reset daily AI counter if UTC day rolled over,
    and reserve `count` AI generation slots before calling the LLM provider.
    """
    quota = lock_org_quota(db, org_id, now=now)
    _reset_ai_period_if_needed(quota, now=now)

    used_plus_reserved = quota.ai_generations_today + quota.ai_reserved_today
    limit = quota.daily_ai_generation_limit
    remaining = max(0, limit - used_plus_reserved)

    if used_plus_reserved + count > limit:
        raise QuotaExceededError(
            f"Daily AI generation limit reached ({used_plus_reserved}/{limit}). Resets at midnight UTC.",
            resource="ai_generations_per_day",
            used=used_plus_reserved,
            limit=limit,
            remaining=remaining,
            reset_at="midnight UTC",
        )

    quota.ai_reserved_today += count
    db.commit()
    db.refresh(quota)
    return quota


def commit_ai_generation_quota(db: Session, org_id: UUID, count: int = 1, *, now: Optional[datetime] = None) -> None:
    """Convert reserved AI slots into committed daily AI usage."""
    quota = lock_org_quota(db, org_id, now=now)
    _reset_ai_period_if_needed(quota, now=now)
    released = min(quota.ai_reserved_today, max(0, count))
    quota.ai_reserved_today = max(0, quota.ai_reserved_today - released)
    quota.ai_generations_today += max(0, count)
    db.commit()


def release_ai_generation_quota(db: Session, org_id: UUID, count: int = 1, *, now: Optional[datetime] = None) -> None:
    """Release reserved AI slots after a definite non-ambiguous provider failure."""
    quota = lock_org_quota(db, org_id, now=now)
    _reset_ai_period_if_needed(quota, now=now)
    quota.ai_reserved_today = max(0, quota.ai_reserved_today - max(0, count))
    db.commit()


def _next_utc_day_iso(now: Optional[datetime] = None) -> str:
    ts = _utc_now(now)
    next_day = ts.date() + timedelta(days=1)
    return datetime.combine(next_day, datetime.min.time()).isoformat() + "Z"


def _next_utc_month_iso(now: Optional[datetime] = None) -> str:
    ts = _utc_now(now)
    d = ts.date()
    if d.month == 12:
        next_month = d.replace(year=d.year + 1, month=1, day=1)
    else:
        next_month = d.replace(month=d.month + 1, day=1)
    return datetime.combine(next_month, datetime.min.time()).isoformat() + "Z"


def get_quota_status(db: Session, org_id: UUID) -> dict:
    """Return structured quota usage and limits for an organization."""
    from app.services.campaign_guard import user_daily_send_usage_count

    quota = lock_org_quota(db, org_id)
    email_reset = _reset_email_period_if_needed(quota)
    discovery_reset = _reset_discovery_period_if_needed(quota)
    ai_reset = _reset_ai_period_if_needed(quota)
    if email_reset or discovery_reset or ai_reset:
        db.flush()

    email_used = user_daily_send_usage_count(db, org_id)
    email_limit = effective_daily_email_limit(db, org_id, quota)
    active_campaigns = (
        db.query(func.count(Campaign.id))
        .filter(Campaign.user_id == org_id, Campaign.status == CampaignStatus.ACTIVE)
        .scalar()
        or 0
    )
    stored_leads = db.query(func.count(Lead.id)).filter(Lead.org_id == org_id).scalar() or 0
    discovery_committed = quota.discovery_used_this_month
    discovery_reserved = quota.discovery_reserved_this_month
    discovery_used = discovery_committed + discovery_reserved
    ai_committed = quota.ai_generations_today
    ai_reserved = quota.ai_reserved_today
    ai_used = ai_committed + ai_reserved

    # Max sequence steps currently configured on any campaign owned by this user
    step_counts_subq = (
        db.query(func.count(SequenceStep.id).label("step_count"))
        .join(Campaign, Campaign.id == SequenceStep.campaign_id)
        .filter(Campaign.user_id == org_id)
        .group_by(SequenceStep.campaign_id)
        .subquery()
    )
    max_campaign_steps_used = db.query(func.max(step_counts_subq.c.step_count)).scalar() or 0

    return {
        "org_id": str(org_id),
        "emails_sent": email_used,
        "email_limit": email_limit,
        "configured_email_limit": quota.email_limit_per_period,
        "emails_remaining": max(0, email_limit - email_used),
        "email_reset_at": _next_utc_day_iso(),
        "active_campaigns": active_campaigns,
        "max_active_campaigns": quota.max_active_campaigns,
        "active_campaigns_remaining": max(0, quota.max_active_campaigns - active_campaigns),
        "stored_leads": stored_leads,
        "max_stored_leads": quota.max_stored_leads,
        "stored_leads_remaining": max(0, quota.max_stored_leads - stored_leads),
        "discovery_used": discovery_used,
        "discovery_committed": discovery_committed,
        "discovery_reserved": discovery_reserved,
        "monthly_discovery_limit": quota.monthly_discovery_limit,
        "discovery_remaining": max(0, quota.monthly_discovery_limit - discovery_used),
        "discovery_reset_at": _next_utc_month_iso(),
        "max_sequence_steps": quota.max_sequence_steps,
        "max_campaign_steps_used": max_campaign_steps_used,
        "ai_generations_used": ai_used,
        "ai_generations_committed": ai_committed,
        "ai_generations_reserved": ai_reserved,
        "daily_ai_generation_limit": quota.daily_ai_generation_limit,
        "ai_generations_remaining": max(0, quota.daily_ai_generation_limit - ai_used),
        "ai_reset_at": _next_utc_day_iso(),
        "period_type": quota.period_type,
        "period_start": quota.period_start.isoformat(),
        "discovery_period_start": quota.discovery_period_start.isoformat(),
        "ai_period_start": quota.ai_period_start.isoformat(),
    }


def update_org_quotas_admin(
    db: Session,
    org_id: UUID,
    updates: dict,
    *,
    commit: bool = True,
) -> tuple[OrgQuota, dict]:
    """Transactionally update per-account quota limits and return (quota, changes_dict)."""
    quota = lock_org_quota(db, org_id)
    allowed_fields = (
        "email_limit_per_period",
        "max_active_campaigns",
        "max_stored_leads",
        "monthly_discovery_limit",
        "max_sequence_steps",
        "daily_ai_generation_limit",
    )
    changes = {}
    for field in allowed_fields:
        if field in updates and updates[field] is not None:
            new_val = int(updates[field])
            old_val = getattr(quota, field)
            if new_val != old_val:
                setattr(quota, field, new_val)
                changes[field] = {"old": old_val, "new": new_val}
    db.flush()
    if commit:
        db.commit()
        db.refresh(quota)
    return quota, changes


def update_quota_limit(db: Session, org_id: UUID, new_limit: int, period_type: str = "daily") -> OrgQuota:
    """Update email quota limit for organization."""
    quota = get_or_create_quota(db, org_id)
    quota.email_limit_per_period = new_limit
    quota.period_type = period_type
    db.commit()
    db.refresh(quota)
    return quota
