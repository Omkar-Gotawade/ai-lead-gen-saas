"""Campaign send safety guards (daily warmup caps, DNC checks)."""
from datetime import datetime, timedelta
from uuid import UUID
from typing import Optional

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.models.campaign import Campaign, CampaignStatus
from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
from app.models.sending_log import SendingLog, SendStatus
from app.models.user import User


STRICT_SAFE_MODE_CAP_WARMUP = 30
STRICT_SAFE_MODE_CAP_STABLE = 60


def warmup_limit_for_user(day: int) -> int:
    """Warmup function: day1=10, +5/day, cap=200."""
    if day <= 1:
        return 10
    return min(10 + (day - 1) * 5, 200)


def get_user_day_number(db: Session, user_id: UUID) -> int:
    first_sent = db.query(
        func.min(func.coalesce(SendingLog.sent_at, SendingLog.failed_at))
    ).filter(
        SendingLog.user_id == user_id,
        SendingLog.status.in_([SendStatus.SENT, SendStatus.AMBIGUOUS]),
        or_(SendingLog.sent_at.isnot(None), SendingLog.failed_at.isnot(None)),
    ).scalar()

    if not first_sent:
        return 1

    delta = datetime.utcnow().date() - first_sent.date()
    return max(delta.days + 1, 1)


def sent_today_count(db: Session, user_id: UUID) -> int:
    start, end = _utc_day_bounds()
    return db.query(func.count(SendingLog.id)).filter(
        SendingLog.user_id == user_id,
        SendingLog.status == SendStatus.SENT,
        SendingLog.sent_at >= start,
        SendingLog.sent_at < end,
    ).scalar() or 0


def _utc_day_bounds(now: Optional[datetime] = None) -> tuple[datetime, datetime]:
    timestamp = now or datetime.utcnow()
    start = datetime.combine(timestamp.date(), datetime.min.time())
    return start, start + timedelta(days=1)


def user_daily_send_usage_count(
    db: Session,
    user_id: UUID,
    *,
    now: Optional[datetime] = None,
    exclude_sending_log_id: Optional[UUID] = None,
) -> int:
    """Count accepted, ambiguous, and today's in-flight quota reservations."""
    start, end = _utc_day_bounds(now)
    accepted_today = and_(
        SendingLog.status == SendStatus.SENT,
        SendingLog.sent_at >= start,
        SendingLog.sent_at < end,
    )
    ambiguous_today = and_(
        SendingLog.status == SendStatus.AMBIGUOUS,
        func.coalesce(SendingLog.failed_at, SendingLog.created_at) >= start,
        func.coalesce(SendingLog.failed_at, SendingLog.created_at) < end,
    )
    reservation_today = and_(
        SendingLog.status.in_([SendStatus.CLAIMED, SendStatus.SENDING]),
        SendingLog.created_at >= start,
        SendingLog.created_at < end,
    )
    query = db.query(func.count(SendingLog.id)).filter(
        SendingLog.user_id == user_id,
        or_(accepted_today, ambiguous_today, reservation_today),
    )
    if exclude_sending_log_id:
        query = query.filter(SendingLog.id != exclude_sending_log_id)
    return query.scalar() or 0


def lock_user_daily_send_capacity(
    db: Session,
    user_id: UUID,
    *,
    now: Optional[datetime] = None,
    exclude_sending_log_id: Optional[UUID] = None,
) -> bool:
    """Serialize a send claim with other claims for the same account against effective daily limit."""
    from app.services.quota import QuotaExceededError, reserve_email_send_capacity

    try:
        reserve_email_send_capacity(
            db,
            user_id,
            count=1,
            now=now,
            exclude_sending_log_id=exclude_sending_log_id,
        )
        return True
    except QuotaExceededError:
        return False


def strict_safe_mode_daily_cap(db: Session, user_id: UUID) -> int:
    """Return strict safe-mode daily cap for autopilot splitting.

    - Day 1-14: 30/day
    - Day 15+: 60/day
    """
    day = get_user_day_number(db, user_id)
    if day <= 14:
        return STRICT_SAFE_MODE_CAP_WARMUP
    return STRICT_SAFE_MODE_CAP_STABLE


def next_utc_day_window_start(now: Optional[datetime] = None) -> datetime:
    """Return next UTC day start plus a small offset for queue smoothing."""
    ts = now or datetime.utcnow()
    next_day = (ts + timedelta(days=1)).date()
    return datetime.combine(next_day, datetime.min.time()) + timedelta(minutes=5)


def enforce_campaign_send_limit(db: Session, campaign_id: UUID, campaign_lead_id: UUID, user_id: UUID) -> Optional[datetime]:
    """Defer sends to next day when strict safe-mode daily cap is reached.

    Returns:
        datetime for deferred retry window when capped, otherwise None.
    """
    campaign = db.query(Campaign).filter(
        Campaign.id == campaign_id,
        Campaign.user_id == user_id,
    ).first()
    campaign_lead = db.query(CampaignLead).filter(
        CampaignLead.id == campaign_lead_id,
        CampaignLead.campaign_id == campaign_id,
    ).first()

    if (
        not campaign
        or not campaign_lead
        or campaign.status not in (CampaignStatus.ACTIVE, CampaignStatus.PAUSED)
        or campaign_lead.status in (
            CampaignLeadStatus.STOPPED.value,
            CampaignLeadStatus.COMPLETED.value,
        )
    ):
        return None

    from app.services.quota import effective_daily_email_limit

    limit = effective_daily_email_limit(db, user_id)
    sent_today = user_daily_send_usage_count(db, user_id)

    if sent_today >= limit:
        deferred_until = next_utc_day_window_start()
        campaign_lead.next_run_at = deferred_until
        campaign_lead.stop_reason = "deferred_daily_quota"

        db.commit()
        return deferred_until

    return None
