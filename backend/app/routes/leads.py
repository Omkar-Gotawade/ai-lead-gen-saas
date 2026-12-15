"""Lead management routes."""
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File
from sqlalchemy.orm import Session
from typing import List, Optional
from uuid import UUID
from ..database import get_db
from ..schemas.lead import LeadCreate, LeadUpdate, LeadResponse, LeadListResponse
from ..services.leads import LeadService
from ..services.auth import get_current_user
from ..services.quota import (
    QuotaExceededError,
    commit_ai_generation_quota,
    lock_org_quota,
    raise_quota_http_error,
    release_ai_generation_quota,
    reserve_ai_generation_quota,
    reserve_stored_lead_capacity,
)
from ..services.rate_limiter import enforce_rate_limit
from ..services.redis_service import RedisService
from ..services.validation import normalize_email
from ..models.user import User
from ..workers.tasks import enrich_lead_task

router = APIRouter(prefix="/leads", tags=["Leads"])

@router.post("/bulk-add", status_code=status.HTTP_201_CREATED)
async def bulk_add_leads(
    leads: List[LeadCreate],
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Bulk add leads.
    """
    lead_service = LeadService(db)
    quota = lock_org_quota(db, current_user.id)
    from sqlalchemy import func
    from ..models.lead import Lead as LeadModel

    current_count = db.query(func.count(LeadModel.id)).filter(LeadModel.org_id == current_user.id).scalar() or 0
    remaining = max(0, quota.max_stored_leads - current_count)

    created_leads = []
    skipped_duplicate = 0
    rejected_quota = 0
    seen_emails = set()
    for lead_data in leads:
        normalized = normalize_email(str(lead_data.email))
        lead_data.email = normalized
        if normalized in seen_emails or db.query(LeadModel.id).filter(
            LeadModel.org_id == current_user.id,
            LeadModel.email == normalized,
        ).first():
            skipped_duplicate += 1
            continue
        if remaining <= 0:
            rejected_quota += 1
            continue
        try:
            lead = lead_service.create_lead(lead_data, org_id=current_user.id)
            created_leads.append(lead)
            seen_emails.add(normalized)
            remaining -= 1
        except ValueError:
            skipped_duplicate += 1
    return {
        "message": f"Successfully added {len(created_leads)} leads",
        "added": len(created_leads),
        "skipped_duplicate": skipped_duplicate,
        "rejected_quota": rejected_quota,
    }



@router.get("", response_model=LeadListResponse)
async def list_leads(
    page: int = 1,
    page_size: int = 50,
    search: Optional[str] = None,
    send_eligibility: Optional[str] = None,
    verification_status: Optional[str] = None,
    confidence: Optional[int] = None,
    company: Optional[str] = None,
    job_title: Optional[str] = None,
    email_source: Optional[str] = None,
    generic: Optional[bool] = None,
    industry: Optional[str] = None,
    location: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get paginated list of leads for the current user.

    Args:
        page: Page number (default: 1)
        page_size: Number of leads per page (default: 50)
        search: Optional search term
        db: Database session
        current_user: Authenticated user

    Returns:
        LeadListResponse: Paginated list of leads
    """
    filters = {
        "send_eligibility": send_eligibility,
        "verification_status": verification_status,
        "confidence": confidence,
        "company": company,
        "job_title": job_title,
        "email_source": email_source,
        "generic": generic,
        "industry": industry,
        "location": location
    }
    # Remove None values
    filters = {k: v for k, v in filters.items() if v is not None}
    
    lead_service = LeadService(db)
    result = lead_service.get_leads(page=page, page_size=page_size, org_id=current_user.id, search=search, filters=filters)
    return result


@router.post("", response_model=LeadResponse, status_code=status.HTTP_201_CREATED)
async def create_lead(
    lead_data: LeadCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Create a new lead.
    
    Args:
        lead_data: Lead creation data
        db: Database session
        current_user: Authenticated user
        
    Returns:
        LeadResponse: Created lead information
    """
    lead_service = LeadService(db)
    lead_data.email = normalize_email(str(lead_data.email))
    from ..models.lead import Lead as LeadModel

    if db.query(LeadModel.id).filter(
        LeadModel.org_id == current_user.id,
        LeadModel.email == lead_data.email,
    ).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Lead with this email already exists",
        )
    try:
        reserve_stored_lead_capacity(db, current_user.id, 1, allow_partial=False)
    except QuotaExceededError as exc:
        raise_quota_http_error(exc)
    try:
        lead = lead_service.create_lead(lead_data, org_id=current_user.id)
        return lead
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e)
        )


@router.get("/{lead_id}", response_model=LeadResponse)
async def get_lead(
    lead_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get a single lead by ID (only if owned by current user).

    Args:
        lead_id: Lead UUID
        db: Database session
        current_user: Authenticated user

    Returns:
        LeadResponse: Lead information

    Raises:
        HTTPException: If lead not found or not authorized
    """
    lead_service = LeadService(db)
    lead = lead_service.get_lead(lead_id, org_id=current_user.id)

    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )

    return lead


@router.put("/{lead_id}", response_model=LeadResponse)
async def update_lead(
    lead_id: UUID,
    lead_data: LeadUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Update a lead (only if owned by current user).

    Args:
        lead_id: Lead UUID
        lead_data: Lead update data
        db: Database session
        current_user: Authenticated user

    Returns:
        LeadResponse: Updated lead information

    Raises:
        HTTPException: If lead not found or not authorized
    """
    lead_service = LeadService(db)
    # First verify ownership
    existing_lead = lead_service.get_lead(lead_id, org_id=current_user.id)
    if not existing_lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )

    lead = lead_service.update_lead(lead_id, lead_data, user_id=current_user.id)

    return lead


@router.delete("/{lead_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_lead(
    lead_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Delete a lead (only if owned by current user).

    Args:
        lead_id: Lead UUID
        db: Database session
        current_user: Authenticated user

    Raises:
        HTTPException: If lead not found or not authorized
    """
    lead_service = LeadService(db)
    # First verify ownership
    existing_lead = lead_service.get_lead(lead_id, org_id=current_user.id)
    if not existing_lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )

    success = lead_service.delete_lead(lead_id)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )


@router.post("/upload_csv", status_code=status.HTTP_201_CREATED)
async def upload_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Upload CSV file to create multiple leads.
    
    Args:
        file: CSV file
        db: Database session
        current_user: Authenticated user
        
    Returns:
        dict: Upload result with count of created leads
        
    Raises:
        HTTPException: If CSV is invalid or processing fails
    """
    if not file.filename.endswith('.csv'):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File must be a CSV"
        )
    
    lead_service = LeadService(db)
    
    try:
        contents = await file.read()
        summary = lead_service.create_leads_from_csv(contents, org_id=current_user.id)
        
        return {
            "message": "CSV uploaded successfully",
            "added": summary["added"],
            "skipped": summary["skipped"],
            "duplicates": summary["duplicates"],
            "rejected_quota": summary.get("rejected_quota", 0),
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error processing CSV: {str(e)}"
        )


@router.post("/{lead_id}/enrich", status_code=status.HTTP_202_ACCEPTED)
async def enrich_lead(
    lead_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Enqueue background job to enrich lead data.
    
    Args:
        lead_id: Lead UUID
        db: Database session
        current_user: Authenticated user
        
    Returns:
        dict: Job enqueued confirmation
        
    Raises:
        HTTPException: If lead not found
    """
    lead_service = LeadService(db)
    lead = lead_service.get_lead(lead_id, org_id=current_user.id)
    
    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )

    enforce_rate_limit("lead_enrich", str(current_user.id))

    dedup_key = f"dedup:enrich:{current_user.id}:{lead_id}"
    redis_client = RedisService.get_client()
    dedup_acquired = False
    if redis_client:
        try:
            dedup_acquired = bool(redis_client.set(dedup_key, "1", ex=60, nx=True))
        except Exception:
            dedup_acquired = True
        if not dedup_acquired:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Lead enrichment job already queued for this lead.",
            )

    try:
        reserve_ai_generation_quota(db, current_user.id, count=1)
    except QuotaExceededError as exc:
        if redis_client and dedup_acquired:
            try:
                redis_client.delete(dedup_key)
            except Exception:
                pass
        raise_quota_http_error(exc)

    try:
        task = enrich_lead_task.delay(str(lead_id))
    except Exception as exc:
        release_ai_generation_quota(db, current_user.id, count=1)
        if redis_client and dedup_acquired:
            try:
                redis_client.delete(dedup_key)
            except Exception:
                pass
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to enqueue lead enrichment task.",
        ) from exc

    commit_ai_generation_quota(db, current_user.id, count=1)
    return {
        "message": "Lead enrichment job enqueued",
        "lead_id": str(lead_id),
        "task_id": task.id
    }


@router.get("/{lead_id}/score")
async def get_lead_score(
    lead_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Return the current LeadScore for a lead."""
    from ..models.lead_score import LeadScore

    lead_service = LeadService(db)
    lead = lead_service.get_lead(lead_id, org_id=current_user.id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    score = db.query(LeadScore).filter(LeadScore.contact_id == lead_id).first()
    if not score:
        raise HTTPException(status_code=404, detail="No score found for this lead")

    return {
        "lead_id": str(lead_id),
        "person_confidence": score.person_confidence,
        "email_confidence": score.email_confidence,
        "overall_confidence": score.overall_confidence,
        "send_eligibility": score.send_eligibility,
        "reason": score.reason,
        "scored_at": score.created_at,
    }


@router.post("/{lead_id}/rescore", status_code=200)
async def rescore_lead(
    lead_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Recompute and persist the LeadScore for a lead."""
    from ..models.lead_score import LeadScore
    from ..models.contact_email import ContactEmail
    from ..services.email_validation import validate_email_address
    from ..services.lead_scoring import calculate_lead_score

    lead_service = LeadService(db)
    lead = lead_service.get_lead(lead_id, org_id=current_user.id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    # Use the primary email from ContactEmail if available, fallback to lead.email
    contact_email = (
        db.query(ContactEmail)
        .filter(ContactEmail.contact_id == lead_id)
        .order_by(ContactEmail.created_at.asc())
        .first()
    )
    email_address = (contact_email.email if contact_email else lead.email) or ""
    email_source = (contact_email.source if contact_email else "unknown") or "unknown"

    validation_data = validate_email_address(email_address)
    score_data = calculate_lead_score(
        contact=lead,
        email_data=validation_data,
        email_source=email_source
    )

    score = db.query(LeadScore).filter(LeadScore.contact_id == lead_id).first()
    if score:
        score.person_confidence = score_data["person_confidence"]
        score.email_confidence = score_data["email_confidence"]
        score.overall_confidence = score_data["overall_confidence"]
        score.send_eligibility = score_data["send_eligibility"]
        score.reason = score_data["reason"]
    else:
        score = LeadScore(
            contact_id=lead_id,
            **score_data
        )
        db.add(score)

    db.commit()
    db.refresh(score)

    return {
        "lead_id": str(lead_id),
        "person_confidence": score.person_confidence,
        "email_confidence": score.email_confidence,
        "overall_confidence": score.overall_confidence,
        "send_eligibility": score.send_eligibility,
        "reason": score.reason,
    }


@router.post("/{lead_id}/linkedin-enrich", response_model=LeadResponse)
async def enrich_lead_from_linkedin(
    lead_id: UUID,
    linkedin_url: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Enrich lead data from LinkedIn profile URL.
    
    Uses 3rd-party enrichment API (configured in settings) to fetch:
    - Job title
    - Seniority level
    - Company size
    - LinkedIn headline
    
    Args:
        lead_id: Lead UUID
        linkedin_url: LinkedIn profile URL
        db: Database session
        current_user: Authenticated user
        
    Returns:
        LeadResponse: Updated lead with enriched data
        
    Raises:
        HTTPException: If lead not found or enrichment fails
    """
    from ..services.linkedin_enrichment import enrich_linkedin_profile
    from ..config import settings
    import logging
    
    logger = logging.getLogger(__name__)
    
    lead_service = LeadService(db)
    lead = lead_service.get_lead(lead_id, org_id=current_user.id)
    
    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )
    
    # Get enrichment API key from settings
    enrichment_api_key = getattr(settings, 'ENRICHMENT_API_KEY', None)
    enrichment_provider = getattr(settings, 'ENRICHMENT_PROVIDER', 'clearbit')
    
    if not enrichment_api_key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="LinkedIn enrichment not configured. Set ENRICHMENT_API_KEY in environment."
        )

    enforce_rate_limit("lead_enrich", str(current_user.id))
    try:
        reserve_ai_generation_quota(db, current_user.id, count=1)
    except QuotaExceededError as exc:
        raise_quota_http_error(exc)

    try:
        # Call enrichment service
        result = enrich_linkedin_profile(
            linkedin_url=linkedin_url,
            provider=enrichment_provider,
            api_key=enrichment_api_key
        )
        
        if not result['success']:
            release_ai_generation_quota(db, current_user.id, count=1)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"LinkedIn enrichment failed: {result.get('error', 'Unknown error')}"
            )
        
        # Update lead with enriched data
        lead.linkedin_url = linkedin_url
        if result.get('job_title'):
            lead.job_title = result['job_title']
        if result.get('seniority'):
            lead.seniority = result['seniority']
        if result.get('company_size'):
            lead.company_size = result['company_size']
        if result.get('linkedin_headline'):
            lead.linkedin_headline = result['linkedin_headline']
        
        db.commit()
        db.refresh(lead)
        commit_ai_generation_quota(db, current_user.id, count=1)
        
        logger.info(f"Successfully enriched lead {lead_id} from LinkedIn")
        
        return lead
    except HTTPException:
        raise
    except Exception:
        release_ai_generation_quota(db, current_user.id, count=1)
        raise
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"LinkedIn enrichment failed for lead {lead_id}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Enrichment failed: {str(e)}"
        )


@router.post("/bulk/tags", status_code=status.HTTP_202_ACCEPTED)
async def bulk_add_tags(
    lead_ids: List[UUID],
    tags: List[str],
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Add tags to multiple leads in bulk."""
    from ..models.lead_tag import LeadTag

    if not lead_ids or not tags:
        raise HTTPException(status_code=400, detail="lead_ids and tags are required")

    # Verify all leads exist and belong to the authenticated user before mutating
    from ..models.lead import Lead

    unique_ids = set(lead_ids)
    owned_count = db.query(Lead.id).filter(
        Lead.id.in_(unique_ids),
        Lead.org_id == current_user.id,
    ).count()
    if owned_count != len(unique_ids):
        raise HTTPException(status_code=404, detail="One or more leads not found")

    added_count = 0

    for lead_id in lead_ids:
        for tag in tags:
            # Check if tag exists
            existing = db.query(LeadTag).filter(
                LeadTag.lead_id == lead_id,
                LeadTag.tag == tag
            ).first()

            if not existing:
                lead_tag = LeadTag(lead_id=lead_id, tag=tag)
                db.add(lead_tag)
                added_count += 1

    db.commit()

    return {
        "message": "Bulk tag operation completed",
        "leads_processed": len(lead_ids),
        "tags_added": added_count
    }


@router.post("/{lead_id}/tags", status_code=status.HTTP_201_CREATED)
async def add_lead_tag(
    lead_id: UUID,
    tag: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Add a tag to a lead."""
    from ..models.lead_tag import LeadTag
    
    lead_service = LeadService(db)
    lead = lead_service.get_lead(lead_id, org_id=current_user.id)
    
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    
    # Check if tag already exists
    existing_tag = db.query(LeadTag).filter(
        LeadTag.lead_id == lead_id,
        LeadTag.tag == tag
    ).first()
    
    if existing_tag:
        return {"message": "Tag already exists", "tag": tag}
    
    # Create new tag
    lead_tag = LeadTag(lead_id=lead_id, tag=tag)
    db.add(lead_tag)
    db.commit()

    return {"message": "Tag added successfully", "tag": tag}


@router.delete("/{lead_id}/tags/{tag}")
async def remove_lead_tag(
    lead_id: UUID,
    tag: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Remove a tag from a lead."""
    from ..models.lead_tag import LeadTag
    
    lead_service = LeadService(db)
    lead = lead_service.get_lead(lead_id, org_id=current_user.id)
    
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    
    # Find and delete tag
    lead_tag = db.query(LeadTag).filter(
        LeadTag.lead_id == lead_id,
        LeadTag.tag == tag
    ).first()
    
    if not lead_tag:
        raise HTTPException(status_code=404, detail="Tag not found")
    
    db.delete(lead_tag)
    db.commit()

    return {"message": "Tag removed successfully"}


@router.get("/{lead_id}/tags")
async def get_lead_tags(
    lead_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get all tags for a lead."""
    from ..models.lead_tag import LeadTag
    
    lead_service = LeadService(db)
    lead = lead_service.get_lead(lead_id, org_id=current_user.id)
    
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    
    tags = db.query(LeadTag).filter(LeadTag.lead_id == lead_id).all()
    
    return {
        "lead_id": str(lead_id),
        "tags": [tag.tag for tag in tags]
    }
