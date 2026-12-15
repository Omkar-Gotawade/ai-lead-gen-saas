"""Metrics API endpoints for analytics and reporting."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import Optional, List
from datetime import datetime, date, timedelta
from uuid import UUID
import logging

from app.database import get_db
from app.models.user import User
from app.models.sending_log import SendingLog, SendStatus
from app.models.lead import Lead
from app.models.campaign import Campaign
from app.models.campaign_lead import CampaignLead
from app.services.auth import get_current_user
from pydantic import BaseModel

router = APIRouter()
logger = logging.getLogger(__name__)


class MetricsOverview(BaseModel):
    """Overview metrics response."""
    emails_sent: int
    emails_accepted: int
    emails_delivered: int
    replies: int
    reply_rate: float
    bounces: int
    bounce_rate: float
    unique_leads_contacted: int
    emails_failed: int = 0
    emails_pending: int = 0
    emails_ambiguous: int = 0
    period_start: date
    period_end: date


class TimelineDataPoint(BaseModel):
    """Single data point for timeline chart."""
    date: str
    sent: int
    accepted: int = 0
    replies: int
    bounces: int
    delivered: int
    failed: int = 0
    pending: int = 0
    ambiguous: int = 0


class TimelineResponse(BaseModel):
    """Timeline metrics response."""
    data: List[TimelineDataPoint]
    period: str
    total_sent: int
    total_accepted: int = 0
    total_delivered: int = 0
    total_replies: int
    total_bounces: int
    total_failed: int = 0
    total_pending: int = 0
    total_ambiguous: int = 0


class RepliedLeadItem(BaseModel):
    """Single replied lead row."""
    campaign_id: str
    campaign_name: str
    lead_id: str
    first_name: str
    last_name: str
    email: str
    company: Optional[str]
    title: Optional[str]
    replied_at: datetime
    reply_message_id: Optional[str]
    stop_reason: Optional[str]


class RepliedLeadsResponse(BaseModel):
    """Replied leads response."""
    total: int
    leads: List[RepliedLeadItem]


@router.get("/metrics/org/{org_id}/overview", response_model=MetricsOverview)
async def get_metrics_overview(
    org_id: UUID,
    since: Optional[date] = Query(None, description="Start date (YYYY-MM-DD)"),
    until: Optional[date] = Query(None, description="End date (YYYY-MM-DD)"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get overview metrics for an organization.
    
    Returns totals for:
    - Emails sent
    - Emails delivered (from provider events)
    - Replies received
    - Reply rate
    - Bounces
    - Bounce rate
    - Unique leads contacted
    """
    # Verify user has access to this org
    if str(current_user.id) != str(org_id):
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Set default date range (last 30 days)
    if not until:
        until = date.today()
    if not since:
        since = until - timedelta(days=30)
    
    # Convert dates to datetime for queries
    start_dt = datetime.combine(since, datetime.min.time())
    end_dt = datetime.combine(until + timedelta(days=1), datetime.min.time())
    
    # Query sent emails
    accepted_filter = (
        SendingLog.user_id == org_id,
        SendingLog.sent_at >= start_dt,
        SendingLog.sent_at < end_dt,
        SendingLog.status == SendStatus.SENT,
    )
    emails_sent = db.query(func.count(SendingLog.id)).filter(
        *accepted_filter
    ).scalar() or 0
    
    emails_delivered = db.query(func.count(SendingLog.id)).filter(
        SendingLog.user_id == org_id,
        SendingLog.status == SendStatus.SENT,
        SendingLog.delivered_at >= start_dt,
        SendingLog.delivered_at < end_dt,
    ).scalar() or 0

    failed = db.query(func.count(SendingLog.id)).filter(
        SendingLog.user_id == org_id,
        SendingLog.status == SendStatus.FAILED,
        SendingLog.failed_at >= start_dt,
        SendingLog.failed_at < end_dt,
    ).scalar() or 0

    pending = db.query(func.count(SendingLog.id)).filter(
        SendingLog.user_id == org_id,
        SendingLog.status.in_(
            [SendStatus.QUEUED, SendStatus.CLAIMED, SendStatus.SENDING]
        ),
        SendingLog.created_at >= start_dt,
        SendingLog.created_at < end_dt,
    ).scalar() or 0

    ambiguous = db.query(func.count(SendingLog.id)).filter(
        SendingLog.user_id == org_id,
        SendingLog.status == SendStatus.AMBIGUOUS,
        func.coalesce(SendingLog.failed_at, SendingLog.created_at) >= start_dt,
        func.coalesce(SendingLog.failed_at, SendingLog.created_at) < end_dt,
    ).scalar() or 0
    
    # Query replies (from inbound_events)
    replies = db.query(func.count(CampaignLead.id)).join(
        Campaign, CampaignLead.campaign_id == Campaign.id
    ).filter(
        Campaign.user_id == org_id,
        CampaignLead.replied_at >= start_dt,
        CampaignLead.replied_at < end_dt,
    ).scalar() or 0
    
    bounces = db.query(func.count(SendingLog.id)).filter(
        SendingLog.user_id == org_id,
        SendingLog.status == SendStatus.SENT,
        SendingLog.bounced_at >= start_dt,
        SendingLog.bounced_at < end_dt,
    ).scalar() or 0
    
    # Query unique leads contacted
    unique_leads = db.query(func.count(func.distinct(SendingLog.lead_id))).filter(
        SendingLog.user_id == org_id,
        SendingLog.status == SendStatus.SENT,
        SendingLog.sent_at >= start_dt,
        SendingLog.sent_at < end_dt,
    ).scalar() or 0
    
    # Calculate rates
    reply_rate = (replies / emails_sent * 100) if emails_sent > 0 else 0.0
    bounce_rate = (bounces / emails_sent * 100) if emails_sent > 0 else 0.0
    
    return MetricsOverview(
        emails_sent=emails_sent,
        emails_accepted=emails_sent,
        emails_delivered=emails_delivered,
        replies=replies,
        reply_rate=round(reply_rate, 2),
        bounces=bounces,
        bounce_rate=round(bounce_rate, 2),
        unique_leads_contacted=unique_leads,
        emails_failed=failed,
        emails_pending=pending,
        emails_ambiguous=ambiguous,
        period_start=since,
        period_end=until
    )


@router.get("/metrics/org/{org_id}/timeline", response_model=TimelineResponse)
async def get_metrics_timeline(
    org_id: UUID,
    period: str = Query("daily", regex="^(daily|weekly)$"),
    since: Optional[date] = Query(None),
    until: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get timeline metrics for charting.
    
    Returns daily or weekly aggregated data for:
    - Emails sent
    - Replies
    - Bounces
    - Delivered
    """
    # Verify access
    if str(current_user.id) != str(org_id):
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Set default date range
    if not until:
        until = date.today()
    if not since:
        since = until - timedelta(days=30 if period == "daily" else 90)
    
    start_dt = datetime.combine(since, datetime.min.time())
    end_dt = datetime.combine(until + timedelta(days=1), datetime.min.time())
    
    # Determine date truncation based on period
    date_field = SendingLog.sent_at
    date_trunc = func.date_trunc(
        "day" if period == "daily" else "week",
        date_field,
    )
    
    # Query sent emails by date
    sent_by_date = db.query(
        func.date(date_trunc).label('date'),
        func.count(SendingLog.id).label('count')
    ).filter(
        SendingLog.user_id == org_id,
        SendingLog.status == SendStatus.SENT,
        SendingLog.sent_at >= start_dt,
        SendingLog.sent_at < end_dt,
    ).group_by(func.date(date_trunc)).all()
    
    # Query replies by date
    reply_date_trunc = func.date_trunc(
        "day" if period == "daily" else "week",
        CampaignLead.replied_at,
    )
    replies_by_date = db.query(
        func.date(reply_date_trunc).label('date'),
        func.count(CampaignLead.id).label('count')
    ).join(
        Campaign, CampaignLead.campaign_id == Campaign.id
    ).filter(
        Campaign.user_id == org_id,
        CampaignLead.replied_at >= start_dt,
        CampaignLead.replied_at < end_dt,
    ).group_by(func.date(reply_date_trunc)).all()
    
    # Query bounces by sending-log identity so repeated webhook events count once.
    bounce_date_trunc = func.date_trunc(
        "day" if period == "daily" else "week",
        SendingLog.bounced_at,
    )
    bounces_by_date = db.query(
        func.date(bounce_date_trunc).label('date'),
        func.count(SendingLog.id).label('count')
    ).select_from(SendingLog).filter(
        SendingLog.user_id == org_id,
        SendingLog.status == SendStatus.SENT,
        SendingLog.bounced_at >= start_dt,
        SendingLog.bounced_at < end_dt,
    ).group_by(func.date(bounce_date_trunc)).all()
    
    # Query delivered by date
    delivered_date_trunc = func.date_trunc(
        "day" if period == "daily" else "week",
        SendingLog.delivered_at,
    )
    delivered_by_date = db.query(
        func.date(delivered_date_trunc).label('date'),
        func.count(SendingLog.id).label('count')
    ).filter(
        SendingLog.user_id == org_id,
        SendingLog.status == SendStatus.SENT,
        SendingLog.delivered_at >= start_dt,
        SendingLog.delivered_at < end_dt,
    ).group_by(func.date(delivered_date_trunc)).all()

    failed_date_trunc = func.date_trunc(
        "day" if period == "daily" else "week",
        SendingLog.failed_at,
    )
    failed_by_date = db.query(
        func.date(failed_date_trunc).label("date"),
        func.count(SendingLog.id).label("count"),
    ).filter(
        SendingLog.user_id == org_id,
        SendingLog.status == SendStatus.FAILED,
        SendingLog.failed_at >= start_dt,
        SendingLog.failed_at < end_dt,
    ).group_by(func.date(failed_date_trunc)).all()

    pending_date_trunc = func.date_trunc(
        "day" if period == "daily" else "week",
        SendingLog.created_at,
    )
    pending_by_date = db.query(
        func.date(pending_date_trunc).label("date"),
        func.count(SendingLog.id).label("count"),
    ).filter(
        SendingLog.user_id == org_id,
        SendingLog.status.in_(
            [SendStatus.QUEUED, SendStatus.CLAIMED, SendStatus.SENDING]
        ),
        SendingLog.created_at >= start_dt,
        SendingLog.created_at < end_dt,
    ).group_by(func.date(pending_date_trunc)).all()

    ambiguous_date = func.coalesce(SendingLog.failed_at, SendingLog.created_at)
    ambiguous_date_trunc = func.date_trunc(
        "day" if period == "daily" else "week",
        ambiguous_date,
    )
    ambiguous_by_date = db.query(
        func.date(ambiguous_date_trunc).label("date"),
        func.count(SendingLog.id).label("count"),
    ).filter(
        SendingLog.user_id == org_id,
        SendingLog.status == SendStatus.AMBIGUOUS,
        ambiguous_date >= start_dt,
        ambiguous_date < end_dt,
    ).group_by(func.date(ambiguous_date_trunc)).all()
    
    # Convert to dictionaries for easy lookup
    sent_dict = {str(row.date): row.count for row in sent_by_date}
    replies_dict = {str(row.date): row.count for row in replies_by_date}
    bounces_dict = {str(row.date): row.count for row in bounces_by_date}
    delivered_dict = {str(row.date): row.count for row in delivered_by_date}
    failed_dict = {str(row.date): row.count for row in failed_by_date}
    pending_dict = {str(row.date): row.count for row in pending_by_date}
    ambiguous_dict = {str(row.date): row.count for row in ambiguous_by_date}
    
    # Generate all dates in range
    current_date = (
        since
        if period == "daily"
        else since - timedelta(days=since.weekday())
    )
    timeline_data = []
    total_sent = 0
    total_delivered = 0
    total_replies = 0
    total_bounces = 0
    total_failed = 0
    total_pending = 0
    total_ambiguous = 0
    
    while current_date <= until:
        date_str = str(current_date)
        sent = sent_dict.get(date_str, 0)
        replies = replies_dict.get(date_str, 0)
        bounces = bounces_dict.get(date_str, 0)
        delivered = delivered_dict.get(date_str, 0)
        failed = failed_dict.get(date_str, 0)
        pending = pending_dict.get(date_str, 0)
        ambiguous = ambiguous_dict.get(date_str, 0)
        
        timeline_data.append(TimelineDataPoint(
            date=date_str,
            sent=sent,
            accepted=sent,
            replies=replies,
            bounces=bounces,
            delivered=delivered,
            failed=failed,
            pending=pending,
            ambiguous=ambiguous,
        ))
        
        total_sent += sent
        total_delivered += delivered
        total_replies += replies
        total_bounces += bounces
        total_failed += failed
        total_pending += pending
        total_ambiguous += ambiguous
        
        # Increment date
        if period == "daily":
            current_date += timedelta(days=1)
        else:  # weekly
            current_date += timedelta(weeks=1)
    
    return TimelineResponse(
        data=timeline_data,
        period=period,
        total_sent=total_sent,
        total_accepted=total_sent,
        total_delivered=total_delivered,
        total_replies=total_replies,
        total_bounces=total_bounces,
        total_failed=total_failed,
        total_pending=total_pending,
        total_ambiguous=total_ambiguous,
    )


@router.get("/metrics/campaign/{campaign_id}/stats")
async def get_campaign_stats(
    campaign_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get metrics for a specific campaign.
    """
    campaign = db.query(Campaign).filter(
        Campaign.id == campaign_id
    ).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if campaign.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    total_leads = db.query(func.count(CampaignLead.id)).filter(
        CampaignLead.campaign_id == campaign_id
    ).scalar() or 0

    log_counts = db.query(
        func.count(SendingLog.id).filter(
            SendingLog.status == SendStatus.SENT
        ).label("accepted"),
        func.count(SendingLog.id).filter(
            SendingLog.status == SendStatus.SENT,
            SendingLog.delivered_at.isnot(None),
        ).label("delivered"),
        func.count(SendingLog.id).filter(
            SendingLog.status == SendStatus.SENT,
            SendingLog.bounced_at.isnot(None),
        ).label("bounced"),
        func.count(SendingLog.id).filter(
            SendingLog.status == SendStatus.FAILED
        ).label("failed"),
        func.count(SendingLog.id).filter(
            SendingLog.status.in_(
                [SendStatus.QUEUED, SendStatus.CLAIMED, SendStatus.SENDING]
            )
        ).label("pending"),
        func.count(SendingLog.id).filter(
            SendingLog.status == SendStatus.AMBIGUOUS
        ).label("ambiguous"),
    ).filter(SendingLog.campaign_id == campaign_id).one()
    
    replied_leads = db.query(func.count(CampaignLead.id)).filter(
        CampaignLead.campaign_id == campaign_id,
        CampaignLead.replied_at.isnot(None)
    ).scalar() or 0
    
    stopped_leads = db.query(func.count(CampaignLead.id)).filter(
        CampaignLead.campaign_id == campaign_id,
        CampaignLead.status == 'stopped'
    ).scalar() or 0
    
    completed_leads = db.query(func.count(CampaignLead.id)).filter(
        CampaignLead.campaign_id == campaign_id,
        CampaignLead.status == 'completed'
    ).scalar() or 0
    
    return {
        "campaign_id": str(campaign_id),
        "emails_sent": log_counts.accepted,
        "emails_accepted": log_counts.accepted,
        "emails_delivered": log_counts.delivered,
        "bounces": log_counts.bounced,
        "emails_failed": log_counts.failed,
        "emails_pending": log_counts.pending,
        "emails_ambiguous": log_counts.ambiguous,
        "total_leads": total_leads,
        "replied_leads": replied_leads,
        "stopped_leads": stopped_leads,
        "completed_leads": completed_leads,
        "reply_rate": round(
            (replied_leads / log_counts.accepted * 100)
            if log_counts.accepted > 0
            else 0,
            2,
        )
    }


@router.get("/metrics/org/{org_id}/replied-leads", response_model=RepliedLeadsResponse)
async def get_replied_leads(
    org_id: UUID,
    since: Optional[date] = Query(None, description="Start date (YYYY-MM-DD)"),
    until: Optional[date] = Query(None, description="End date (YYYY-MM-DD)"),
    limit: int = Query(25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Return the leads that have replied in the selected period."""
    if str(current_user.id) != str(org_id):
        raise HTTPException(status_code=403, detail="Access denied")

    if not until:
        until = date.today()
    if not since:
        since = until - timedelta(days=30)

    start_dt = datetime.combine(since, datetime.min.time())
    end_dt = datetime.combine(until + timedelta(days=1), datetime.min.time())

    rows = db.query(CampaignLead, Lead, Campaign).join(
        Lead, CampaignLead.lead_id == Lead.id
    ).join(
        Campaign, CampaignLead.campaign_id == Campaign.id
    ).filter(
        Campaign.user_id == org_id,
        CampaignLead.replied_at.isnot(None),
        CampaignLead.replied_at >= start_dt,
        CampaignLead.replied_at < end_dt,
    ).order_by(CampaignLead.replied_at.desc()).limit(limit).all()

    leads = []
    for campaign_lead, lead, campaign in rows:
        leads.append(RepliedLeadItem(
            campaign_id=str(campaign.id),
            campaign_name=campaign.name,
            lead_id=str(lead.id),
            first_name=lead.first_name,
            last_name=lead.last_name,
            email=lead.email,
            company=lead.company,
            title=lead.title,
            replied_at=campaign_lead.replied_at,
            reply_message_id=campaign_lead.reply_message_id,
            stop_reason=campaign_lead.stop_reason,
        ))

    return RepliedLeadsResponse(total=len(leads), leads=leads)
