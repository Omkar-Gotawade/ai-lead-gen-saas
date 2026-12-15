from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from uuid import UUID
from typing import List
from pydantic import BaseModel

from ..database import get_db
from ..models.lead import Lead
from ..services.auth import get_current_user
from ..services.quota import (
    QuotaExceededError,
    commit_ai_generation_quota,
    raise_quota_http_error,
    release_ai_generation_quota,
    reserve_ai_generation_quota,
)
from ..services.rate_limiter import enforce_rate_limit
from ..services.redis_service import RedisService
from ..workers.verification_worker import verify_lead_task, bulk_verify_leads_task

router = APIRouter(prefix="/api/leads", tags=["verification"])

class BulkVerifyRequest(BaseModel):
    lead_ids: List[UUID]

@router.post("/{lead_id}/verify")
async def verify_single_lead(
    lead_id: UUID, 
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    lead = db.query(Lead).filter(
        Lead.id == lead_id,
        Lead.org_id == current_user.id,
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    enforce_rate_limit("lead_verify", str(current_user.id))

    dedup_key = f"dedup:verify:{current_user.id}:{lead_id}"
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
                detail="Verification already queued for this lead.",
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
        task = verify_lead_task.delay(str(lead_id))
    except Exception as exc:
        release_ai_generation_quota(db, current_user.id, count=1)
        if redis_client and dedup_acquired:
            try:
                redis_client.delete(dedup_key)
            except Exception:
                pass
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to enqueue verification task.",
        ) from exc

    commit_ai_generation_quota(db, current_user.id, count=1)
    return {"message": "Verification queued", "task_id": task.id}

@router.post("/bulk-verify")
async def verify_bulk_leads(
    req: BulkVerifyRequest,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    if not req.lead_ids:
        raise HTTPException(status_code=400, detail="No lead IDs provided")

    unique_ids = list(dict.fromkeys(req.lead_ids))
    owned_count = db.query(Lead.id).filter(
        Lead.id.in_(unique_ids),
        Lead.org_id == current_user.id,
    ).count()
    if owned_count != len(unique_ids):
        raise HTTPException(status_code=404, detail="One or more leads not found")

    enforce_rate_limit("lead_verify", str(current_user.id))

    requested_count = len(unique_ids)
    try:
        reserve_ai_generation_quota(db, current_user.id, count=requested_count)
    except QuotaExceededError as exc:
        raise_quota_http_error(exc)

    str_ids = [str(uid) for uid in unique_ids]
    try:
        task = bulk_verify_leads_task.delay(str_ids)
    except Exception as exc:
        release_ai_generation_quota(db, current_user.id, count=requested_count)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to enqueue bulk verification task.",
        ) from exc

    commit_ai_generation_quota(db, current_user.id, count=requested_count)
    return {
        "message": f"Queued {requested_count} leads for verification",
        "task_id": task.id
    }

@router.get("/{lead_id}/verification")
async def get_lead_verification(
    lead_id: UUID, 
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    lead = db.query(Lead).filter(
        Lead.id == lead_id,
        Lead.org_id == current_user.id,
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
        
    return {
        "lead_id": lead.id,
        "email": lead.email,
        "send_eligibility": lead.send_eligibility,
        "eligibility_reason": lead.eligibility_reason,
        "confidence_score": lead.email_confidence,
        "confidence_reasons": lead.confidence_reasons,
        "verified_at": lead.last_verified_at
    }
