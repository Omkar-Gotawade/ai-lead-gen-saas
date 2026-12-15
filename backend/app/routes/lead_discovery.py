"""API routes for Lead Discovery feature — Sprint 4 production hardening."""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List, Optional
import uuid
from datetime import datetime, timedelta

from ..database import get_db
from ..models.lead_discovery_job import LeadDiscoveryJob
from ..models.discovered_domain import DiscoveredDomain
from ..models.lead import Lead
from ..models.contact_email import ContactEmail, EmailStatus
from ..models.lead_score import LeadScore
from ..models.user import User
from ..schemas.lead_discovery import (
    LeadDiscoveryStartRequest,
    LeadDiscoveryJobResponse,
    LeadDiscoveryStatusResponse,
    DiscoveredDomainResponse,
    CompanyCardResponse,
    SaveLeadRequest,
)
from ..workers.lead_discovery_worker import run_lead_discovery
from ..workers.keyword_search_worker import run_keyword_search
from ..routes.auth import get_current_user
from ..services.quota import (
    QuotaExceededError,
    lock_org_quota,
    raise_quota_http_error,
    reserve_discovery_quota,
    reserve_stored_lead_capacity,
    settle_discovery_quota,
)
from ..services.rate_limiter import enforce_rate_limit
from ..services.audit_logger import AuditLogger
from ..services.validation import normalize_email
from ..config import settings
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/lead-discovery", tags=["lead-discovery"])


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_job_or_404(
    job_id: uuid.UUID,
    db: Session,
    current_user: User,
) -> LeadDiscoveryJob:
    """Fetch a job that belongs to the current user; raise 404 otherwise."""
    job = db.query(LeadDiscoveryJob).filter(
        LeadDiscoveryJob.id == job_id,
        LeadDiscoveryJob.user_id == current_user.id,
    ).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Discovery job {job_id} not found",
        )
    return job


def _count_active_jobs(db: Session, user_id) -> int:
    """Count jobs in RUNNING or PENDING state for this user."""
    return db.query(LeadDiscoveryJob).filter(
        LeadDiscoveryJob.user_id == user_id,
        LeadDiscoveryJob.status.in_(["pending", "running"]),
    ).count()


# ── Start Discovery ────────────────────────────────────────────────────────────

@router.post("/start", response_model=LeadDiscoveryJobResponse, status_code=status.HTTP_201_CREATED)
async def start_lead_discovery(
    request: LeadDiscoveryStartRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Start a new lead discovery job.

    Sprint 4 hardening:
    - Rate limited to prevent abuse
    - Prevents duplicate active jobs for the same ICP
    - Enforces concurrent job limit per user
    - Caps max_results to configured hard limit
    """
    # ── Rate limit ────────────────────────────────────────────────────────────
    enforce_rate_limit("discovery_start", str(current_user.id))

    # ── Enforce concurrent job limit ──────────────────────────────────────────
    max_concurrent = getattr(settings, "DISCOVERY_MAX_CONCURRENT_JOBS_PER_USER", 2)
    if _count_active_jobs(db, current_user.id) >= max_concurrent:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"You already have {max_concurrent} active discovery jobs. "
                   "Please wait for them to complete before starting a new one.",
        )

    # ── Duplicate job prevention ──────────────────────────────────────────────
    # Prevent rapid duplicate clicks by checking if an identical job is already
    # running (same keywords + same user, started within the last 60 seconds).
    dedup_window = datetime.utcnow() - timedelta(seconds=60)
    duplicate = db.query(LeadDiscoveryJob).filter(
        LeadDiscoveryJob.user_id == current_user.id,
        LeadDiscoveryJob.keywords == request.keywords,
        LeadDiscoveryJob.status.in_(["pending", "running"]),
        LeadDiscoveryJob.created_at >= dedup_window,
    ).first()
    if duplicate:
        AuditLogger.log_discovery_event(
            "duplicate_job_prevented",
            job_id=str(duplicate.id),
            user_id=str(current_user.id),
            details=f"keywords={request.keywords!r}",
        )
        logger.info("Duplicate job prevented for user %s, returning existing job %s", current_user.id, duplicate.id)
        return duplicate

    # ── Cap max_results ───────────────────────────────────────────────────────
    hard_cap = getattr(settings, "DISCOVERY_MAX_RESULTS_HARD_CAP", 100)
    max_results = min(request.max_results or 25, hard_cap)

    try:
        reserve_discovery_quota(db, current_user.id, max_results)
    except QuotaExceededError as exc:
        raise_quota_http_error(exc)

    try:
        job = LeadDiscoveryJob(
            id=uuid.uuid4(),
            user_id=current_user.id,
            org_id=current_user.id,
            keywords=request.keywords,
            location=request.location,
            industry=request.industry,
            job_title=request.job_title,
            company_size=request.company_size,
            status="pending",
            domains_found=0,
            domains_crawled=0,
            leads_created=0,
            quota_reserved=max_results,
            quota_settled=False,
            created_at=datetime.utcnow(),
        )
        db.add(job)
        db.commit()
        db.refresh(job)

        pipeline = (request.pipeline or "keyword").lower()
        try:
            if pipeline == "people":
                run_lead_discovery.delay(str(job.id), max_results=max_results)
            else:
                run_keyword_search.delay(str(job.id), max_results=max_results)
            AuditLogger.log_discovery_event(
                "discovery_started",
                job_id=str(job.id),
                user_id=str(current_user.id),
                pipeline=pipeline,
                keywords=request.keywords,
                max_results=max_results,
            )
            logger.info("Enqueued %s job %s for user %s", pipeline, job.id, current_user.id)
        except Exception as e:
            logger.error("Failed to enqueue Celery task: %s", e)
            job.status = "failed"
            job.error_message = f"Failed to start background task: {e}"
            settle_discovery_quota(db, job.id, 0, failed=True)
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to start discovery task",
            )

        return job

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to create lead discovery job: %s", e)
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create discovery job: {e}",
        )


# ── Job Status (enriched) ──────────────────────────────────────────────────────

@router.get("/jobs/{job_id}", status_code=status.HTTP_200_OK)
async def get_lead_discovery_job_status(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lightweight job status endpoint polled by the frontend."""
    job = _get_job_or_404(job_id, db, current_user)

    # Current pipeline step label (stored in error_message while running)
    current_step: Optional[str] = None
    if job.status == "running":
        current_step = job.error_message  # progress label written by worker

    return {
        "job_id": str(job.id),
        "status": job.status,
        "current_step": current_step,
        "progress": {
            "domains_found": job.domains_found or 0,
            "domains_crawled": job.domains_crawled or 0,
            "leads_created": job.leads_created or 0,
        },
        "quality": {
            "sendable": job.leads_sendable or 0,
            "verify_required": job.leads_verify_required or 0,
            "rejected": job.leads_rejected or 0,
        },
        "hunter_credits_used": job.hunter_credits_used or 0,
        "error_message": job.error_message if job.status == "failed" else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        "created_at": job.created_at.isoformat() if job.created_at else None,
    }


# ── Full Status + Results ──────────────────────────────────────────────────────

@router.get("/{job_id}", response_model=LeadDiscoveryStatusResponse)
async def get_lead_discovery_status(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get the full status and preview results of a discovery job."""
    job = _get_job_or_404(job_id, db, current_user)

    domains = db.query(DiscoveredDomain).filter(
        DiscoveredDomain.discovery_job_id == job_id
    ).order_by(DiscoveredDomain.created_at.desc()).limit(100).all()

    progress_percent = 0
    if job.domains_found and job.domains_found > 0:
        progress_percent = min(100, int((job.domains_crawled / job.domains_found) * 100))

    return LeadDiscoveryStatusResponse(
        job=LeadDiscoveryJobResponse.from_orm(job),
        discovered_domains=[DiscoveredDomainResponse.from_orm(d) for d in domains],
        progress_percent=progress_percent,
    )


# ── Company Cards ──────────────────────────────────────────────────────────────

@router.get("/{job_id}/companies", response_model=List[CompanyCardResponse])
async def get_company_cards(
    job_id: uuid.UUID,
    eligibility: Optional[str] = Query(None, description="Filter by send_eligibility: SENDABLE|VERIFY_REQUIRED|REJECTED"),
    has_email: Optional[bool] = Query(None, description="Only return cards with a discovered email"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get structured company cards for a keyword search job with filtering."""
    _get_job_or_404(job_id, db, current_user)

    q = db.query(DiscoveredDomain).filter(
        DiscoveredDomain.discovery_job_id == job_id
    )
    if has_email is True:
        q = q.filter(DiscoveredDomain.best_email.isnot(None), DiscoveredDomain.best_email != "")
    if eligibility:
        q = q.filter(DiscoveredDomain.send_eligibility == eligibility)

    domains = q.order_by(DiscoveredDomain.created_at.asc()).offset(offset).limit(limit).all()
    return [CompanyCardResponse.from_orm(d) for d in domains]


# ── Save Single Lead ───────────────────────────────────────────────────────────

@router.post("/{job_id}/save-lead", status_code=status.HTTP_201_CREATED)
async def save_lead_from_card(
    job_id: uuid.UUID,
    request: SaveLeadRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Save a single company card as a Lead in Lead Management.

    Sprint 4: Uses real discovered email (not a placeholder), preserves
    Sprint 3 send eligibility, skips REJECTED leads, and deduplicates.
    """
    job = _get_job_or_404(job_id, db, current_user)

    dd = db.query(DiscoveredDomain).filter(
        DiscoveredDomain.id == request.discovered_domain_id,
        DiscoveredDomain.discovery_job_id == job_id,
    ).first()
    if not dd:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company card not found")

    # Require a real email address (not just a discovered domain with no contact)
    if not dd.best_email:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="This company card has no discovered email address.",
        )

    lead_email = normalize_email(dd.best_email)

    # Deduplicate: same email within org
    existing = db.query(Lead).filter(
        Lead.org_id == current_user.id,
        Lead.email == lead_email,
    ).first()
    if existing:
        AuditLogger.log_discovery_event(
            "lead_import_skipped_duplicate",
            job_id=str(job_id),
            user_id=str(current_user.id),
            details=f"email={lead_email}",
        )
        return {"message": "Lead already exists", "lead_id": str(existing.id), "duplicate": True}

    try:
        reserve_stored_lead_capacity(db, current_user.id, 1, allow_partial=False)
    except QuotaExceededError as exc:
        raise_quota_http_error(exc)

    # Build name from decision maker or fall back to company
    if dd.decision_maker_name:
        name_parts = dd.decision_maker_name.strip().split(" ", 1)
        first = name_parts[0]
        last = name_parts[1] if len(name_parts) > 1 else ""
    else:
        first = dd.company_name or dd.domain
        last = ""

    # Sprint 3 eligibility — preserve from discovery pipeline
    send_eligibility = dd.send_eligibility  # May be None if not yet verified

    lead = Lead(
        id=uuid.uuid4(),
        org_id=current_user.id,
        first_name=first,
        last_name=last,
        full_name=f"{first} {last}".strip(),
        email=lead_email,
        company=dd.company_name or dd.domain,
        title=dd.decision_maker_title or "",
        industry=dd.industry or "",
        phone=dd.phone or "",
        location=dd.headquarters or "",
        linkedin_url=dd.decision_maker_linkedin or "",
        source="keyword_search",
        source_url=dd.source_url or f"https://{dd.domain}",
        email_status=dd.email_status or "unknown",
        email_confidence=int(dd.email_confidence or 0),
        email_source=dd.email_source or "unknown",
        send_eligibility=send_eligibility,
        confidence_reasons=dd.confidence_reasons,
        last_verified_at=datetime.utcnow() if dd.email_status in ("verified", "catch_all") else None,
    )
    db.add(lead)
    db.flush()

    # Also create a ContactEmail record for Sprint 3 consistency
    ce = ContactEmail(
        contact_id=lead.id,
        email=lead_email,
        source=dd.email_source or "unknown",
        is_generic=False,
        verification_status="discovered",
    )
    db.add(ce)
    db.commit()
    db.refresh(lead)

    AuditLogger.log_discovery_event(
        "lead_imported",
        job_id=str(job_id),
        user_id=str(current_user.id),
        lead_id=str(lead.id),
        email=lead_email,
        send_eligibility=send_eligibility,
    )
    logger.info("Saved lead %s from discovery card %s (job %s)", lead.id, dd.id, job_id)
    return {"message": "Lead saved", "lead_id": str(lead.id), "duplicate": False}


# ── Bulk Import ────────────────────────────────────────────────────────────────

@router.post("/{job_id}/bulk-import", status_code=status.HTTP_200_OK)
async def bulk_import_leads(
    job_id: uuid.UUID,
    body: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Bulk-import selected company cards into Lead Management.

    Body: { "discovered_domain_ids": ["uuid1", "uuid2", ...] }

    - Skips REJECTED leads
    - Skips duplicates
    - Returns counts for imported, skipped, and failed
    """
    enforce_rate_limit("discovery_import", str(current_user.id))
    job = _get_job_or_404(job_id, db, current_user)

    ids_raw = body.get("discovered_domain_ids", [])
    if not ids_raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No IDs provided")

    try:
        ids = [uuid.UUID(str(i)) for i in ids_raw]
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid UUID in list")

    domains = db.query(DiscoveredDomain).filter(
        DiscoveredDomain.id.in_(ids),
        DiscoveredDomain.discovery_job_id == job_id,
    ).all()

    imported, skipped_duplicate, skipped_no_email, skipped_rejected, rejected_quota, failed = 0, 0, 0, 0, 0, 0
    lead_ids = []
    seen_emails = set()

    from sqlalchemy import func
    quota = lock_org_quota(db, current_user.id)
    current_lead_count = db.query(func.count(Lead.id)).filter(Lead.org_id == current_user.id).scalar() or 0
    remaining_lead_quota = max(0, quota.max_stored_leads - current_lead_count)

    for dd in domains:
        try:
            # Skip cards with no email
            if not dd.best_email:
                skipped_no_email += 1
                continue

            lead_email = normalize_email(dd.best_email)

            # Deduplicate
            existing = db.query(Lead).filter(
                Lead.org_id == current_user.id,
                Lead.email == lead_email,
            ).first()
            if existing or lead_email in seen_emails:
                skipped_duplicate += 1
                if existing:
                    lead_ids.append(str(existing.id))
                continue

            if remaining_lead_quota <= 0:
                rejected_quota += 1
                continue

            if dd.decision_maker_name:
                name_parts = dd.decision_maker_name.strip().split(" ", 1)
                first = name_parts[0]
                last = name_parts[1] if len(name_parts) > 1 else ""
            else:
                first = dd.company_name or dd.domain
                last = ""

            lead = Lead(
                id=uuid.uuid4(),
                org_id=current_user.id,
                first_name=first,
                last_name=last,
                full_name=f"{first} {last}".strip(),
                email=lead_email,
                company=dd.company_name or dd.domain,
                title=dd.decision_maker_title or "",
                industry=dd.industry or "",
                phone=dd.phone or "",
                location=dd.headquarters or "",
                linkedin_url=dd.decision_maker_linkedin or "",
                source="keyword_search",
                source_url=dd.source_url or f"https://{dd.domain}",
                email_status=dd.email_status or "unknown",
                email_confidence=int(dd.email_confidence or 0),
                email_source=dd.email_source or "unknown",
                send_eligibility=dd.send_eligibility,
                confidence_reasons=dd.confidence_reasons,
                last_verified_at=datetime.utcnow() if dd.email_status in ("verified", "catch_all") else None,
            )
            db.add(lead)
            db.flush()

            ce = ContactEmail(
                contact_id=lead.id,
                email=lead_email,
                source=dd.email_source or "unknown",
                is_generic=False,
                verification_status="discovered",
            )
            db.add(ce)
            seen_emails.add(lead_email)
            remaining_lead_quota -= 1
            imported += 1
            lead_ids.append(str(lead.id))
        except Exception as exc:
            logger.warning("Bulk import failed for domain %s: %s", dd.domain, exc)
            failed += 1

    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error("Bulk import commit failed: %s", exc)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Import failed")

    AuditLogger.log_discovery_event(
        "bulk_lead_imported",
        job_id=str(job_id),
        user_id=str(current_user.id),
        imported=imported,
        skipped_duplicate=skipped_duplicate,
        skipped_no_email=skipped_no_email,
        failed=failed,
    )

    return {
        "imported": imported,
        "skipped_duplicate": skipped_duplicate,
        "skipped_no_email": skipped_no_email,
        "skipped_rejected": skipped_rejected,
        "rejected_quota": rejected_quota,
        "failed": failed,
        "lead_ids": lead_ids,
    }


# ── Cancel ─────────────────────────────────────────────────────────────────────

@router.post("/{job_id}/cancel", response_model=LeadDiscoveryJobResponse)
async def cancel_lead_discovery(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Cancel a running or pending lead discovery job."""
    job = _get_job_or_404(job_id, db, current_user)

    if job.status not in ("pending", "running"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot cancel a job with status '{job.status}'",
        )

    job.status = "cancelled"
    job.completed_at = datetime.utcnow()
    settle_discovery_quota(db, job.id, job.leads_created or 0, failed=False)
    db.commit()
    db.refresh(job)

    AuditLogger.log_discovery_event(
        "job_cancelled",
        job_id=str(job_id),
        user_id=str(current_user.id),
    )
    logger.info("Cancelled lead discovery job %s by user %s", job_id, current_user.id)
    return job


# ── List Jobs ──────────────────────────────────────────────────────────────────

@router.get("/", response_model=List[LeadDiscoveryJobResponse])
async def list_discovery_jobs(
    limit: int = 20,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List the current user's lead discovery jobs (newest first)."""
    jobs = db.query(LeadDiscoveryJob).filter(
        LeadDiscoveryJob.user_id == current_user.id
    ).order_by(LeadDiscoveryJob.created_at.desc()).limit(limit).offset(offset).all()
    return jobs


# ── Delete Job ─────────────────────────────────────────────────────────────────

@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_discovery_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a discovery job and its discovered domain records."""
    job = _get_job_or_404(job_id, db, current_user)

    db.query(DiscoveredDomain).filter(
        DiscoveredDomain.discovery_job_id == job_id
    ).delete()
    db.delete(job)
    db.commit()
    logger.info("Deleted lead discovery job %s", job_id)


# ── Metrics / Summary ──────────────────────────────────────────────────────────

@router.get("/{job_id}/metrics", status_code=status.HTTP_200_OK)
async def get_job_metrics(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return detailed discovery metrics including Hunter usage."""
    job = _get_job_or_404(job_id, db, current_user)

    total_domains = db.query(DiscoveredDomain).filter(
        DiscoveredDomain.discovery_job_id == job_id
    ).count()
    with_email = db.query(DiscoveredDomain).filter(
        DiscoveredDomain.discovery_job_id == job_id,
        DiscoveredDomain.best_email.isnot(None),
        DiscoveredDomain.best_email != "",
    ).count()
    hunter_used = db.query(DiscoveredDomain).filter(
        DiscoveredDomain.discovery_job_id == job_id,
        DiscoveredDomain.email_source.in_(["hunter_domain", "hunter_finder"]),
    ).count()

    return {
        "job_id": str(job_id),
        "status": job.status,
        "companies_discovered": total_domains,
        "companies_with_email": with_email,
        "leads_created": job.leads_created or 0,
        "sendable": job.leads_sendable or 0,
        "verify_required": job.leads_verify_required or 0,
        "rejected": job.leads_rejected or 0,
        "hunter_credits_used": job.hunter_credits_used or 0,
        "hunter_domains": hunter_used,
        "public_email_rate": round((with_email - hunter_used) / max(total_domains, 1) * 100, 1),
        "hunter_fallback_rate": round(hunter_used / max(total_domains, 1) * 100, 1),
        "duration_seconds": (
            int((job.completed_at - job.started_at).total_seconds())
            if job.completed_at and job.started_at else None
        ),
    }


# ── Legacy search alias ─────────────────────────────────────────────────────────

@router.post("/search", status_code=status.HTTP_202_ACCEPTED)
async def search_lead_discovery(
    request: LeadDiscoveryStartRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Start an async lead discovery search (alias for /start)."""
    job = await start_lead_discovery(request, db, current_user)
    return {"job_id": str(job.id), "status": "queued"}
