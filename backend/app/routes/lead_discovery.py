"""API routes for Lead Discovery feature."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
import uuid
from datetime import datetime

from ..database import get_db
from ..models.lead_discovery_job import LeadDiscoveryJob
from ..models.discovered_domain import DiscoveredDomain
from ..models.lead import Lead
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
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/lead-discovery", tags=["lead-discovery"])


@router.post("/start", response_model=LeadDiscoveryJobResponse, status_code=status.HTTP_201_CREATED)
async def start_lead_discovery(
    request: LeadDiscoveryStartRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Start a new lead discovery job.

    By default uses the keyword search pipeline (structured company cards + decision makers).
    Pass pipeline='people' to use the legacy people-search pipeline (Apollo/Snov/PDL).
    """
    try:
        job = LeadDiscoveryJob(
            id=uuid.uuid4(),
            user_id=current_user.id,
            org_id=current_user.id,
            keywords=request.keywords,
            location=request.location,
            industry=request.industry,
            status="pending",
            domains_found=0,
            domains_crawled=0,
            leads_created=0,
            created_at=datetime.utcnow(),
        )
        db.add(job)
        db.commit()
        db.refresh(job)

        pipeline = (request.pipeline or "keyword").lower()
        try:
            if pipeline == "people":
                run_lead_discovery.delay(str(job.id), max_results=request.max_results or 25)
            else:
                run_keyword_search.delay(str(job.id), max_results=request.max_results or 25)
            logger.info("Enqueued %s job %s for user %s", pipeline, job.id, current_user.id)
        except Exception as e:
            logger.error("Failed to enqueue Celery task: %s", e)
            job.status = "failed"
            job.error_message = f"Failed to start background task: {e}"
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


@router.post("/{job_id}/cancel", response_model=LeadDiscoveryJobResponse)
async def cancel_lead_discovery(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Cancel a running or pending lead discovery job."""
    job = db.query(LeadDiscoveryJob).filter(
        LeadDiscoveryJob.id == job_id,
        LeadDiscoveryJob.user_id == current_user.id,
    ).first()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Discovery job {job_id} not found")

    if job.status not in ("pending", "running"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot cancel a job with status '{job.status}'",
        )

    job.status = "cancelled"
    job.completed_at = datetime.utcnow()
    db.commit()
    db.refresh(job)
    logger.info("Cancelled lead discovery job %s by user %s", job_id, current_user.id)
    return job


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


@router.get("/{job_id}/companies", response_model=List[CompanyCardResponse])
async def get_company_cards(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get structured company cards for a keyword search job."""
    job = db.query(LeadDiscoveryJob).filter(
        LeadDiscoveryJob.id == job_id,
        LeadDiscoveryJob.user_id == current_user.id,
    ).first()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Discovery job {job_id} not found")

    domains = db.query(DiscoveredDomain).filter(
        DiscoveredDomain.discovery_job_id == job_id
    ).order_by(DiscoveredDomain.created_at.asc()).limit(100).all()

    return [CompanyCardResponse.from_orm(d) for d in domains]


@router.post("/{job_id}/save-lead", status_code=status.HTTP_201_CREATED)
async def save_lead_from_card(
    job_id: uuid.UUID,
    request: SaveLeadRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Save a company card as a lead in the leads table.

    If the card has a decision maker, the lead will be created with their name + title.
    Email will be empty (Sprint 2).
    """
    job = db.query(LeadDiscoveryJob).filter(
        LeadDiscoveryJob.id == job_id,
        LeadDiscoveryJob.user_id == current_user.id,
    ).first()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    dd = db.query(DiscoveredDomain).filter(
        DiscoveredDomain.id == request.discovered_domain_id,
        DiscoveredDomain.discovery_job_id == job_id,
    ).first()
    if not dd:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company card not found")

    # Build lead from card data
    if dd.decision_maker_name:
        name_parts = dd.decision_maker_name.split(" ", 1)
        first = name_parts[0]
        last = name_parts[1] if len(name_parts) > 1 else ""
    else:
        first = dd.company_name or dd.domain
        last = ""

    placeholder_email = f"__saved__{uuid.uuid4().hex[:8]}@{dd.domain}"

    # Check if already saved
    existing = db.query(Lead).filter(
        Lead.org_id == current_user.id,
        Lead.email == placeholder_email,
    ).first()
    if existing:
        return {"message": "Lead already saved", "lead_id": str(existing.id)}

    lead = Lead(
        id=uuid.uuid4(),
        org_id=current_user.id,
        first_name=first,
        last_name=last,
        full_name=f"{first} {last}".strip(),
        email=placeholder_email,
        company=dd.company_name or dd.domain,
        title=dd.decision_maker_title or "",
        industry=dd.industry or "",
        phone=dd.phone or "",
        location=dd.headquarters or "",
        linkedin_url=dd.decision_maker_linkedin or "",
        source="keyword_search_manual",
    )
    db.add(lead)
    db.commit()
    db.refresh(lead)

    logger.info("Saved lead %s from keyword search card %s", lead.id, dd.id)
    return {"message": "Lead saved", "lead_id": str(lead.id)}


@router.get("/{job_id}", response_model=LeadDiscoveryStatusResponse)
async def get_lead_discovery_status(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get the status and preview results of a lead discovery job."""
    job = db.query(LeadDiscoveryJob).filter(
        LeadDiscoveryJob.id == job_id,
        LeadDiscoveryJob.user_id == current_user.id,
    ).first()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Discovery job {job_id} not found")

    domains = db.query(DiscoveredDomain).filter(
        DiscoveredDomain.discovery_job_id == job_id
    ).order_by(DiscoveredDomain.created_at.desc()).limit(100).all()

    progress_percent = 0
    if job.domains_found > 0:
        progress_percent = min(100, int((job.domains_crawled / job.domains_found) * 100))

    return LeadDiscoveryStatusResponse(
        job=LeadDiscoveryJobResponse.from_orm(job),
        discovered_domains=[DiscoveredDomainResponse.from_orm(d) for d in domains],
        progress_percent=progress_percent,
    )


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_discovery_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a lead discovery job and its discovered domain / person records."""
    job = db.query(LeadDiscoveryJob).filter(
        LeadDiscoveryJob.id == job_id,
        LeadDiscoveryJob.user_id == current_user.id,
    ).first()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Discovery job {job_id} not found")

    db.query(DiscoveredDomain).filter(
        DiscoveredDomain.discovery_job_id == job_id
    ).delete()
    db.delete(job)
    db.commit()
    logger.info("Deleted lead discovery job %s", job_id)
