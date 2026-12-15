from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from uuid import UUID
from typing import List
from pydantic import BaseModel

from ..database import get_db
from ..models.lead import Lead
from ..services.auth import get_current_user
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
        
    # Queue task
    task = verify_lead_task.delay(str(lead_id))
    return {"message": "Verification queued", "task_id": task.id}

@router.post("/bulk-verify")
async def verify_bulk_leads(
    req: BulkVerifyRequest,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    if not req.lead_ids:
        raise HTTPException(status_code=400, detail="No lead IDs provided")

    unique_ids = set(req.lead_ids)
    owned_count = db.query(Lead.id).filter(
        Lead.id.in_(unique_ids),
        Lead.org_id == current_user.id,
    ).count()
    if owned_count != len(unique_ids):
        raise HTTPException(status_code=404, detail="One or more leads not found")

    str_ids = [str(uid) for uid in req.lead_ids]
    task = bulk_verify_leads_task.delay(str_ids)
    
    return {
        "message": f"Queued {len(req.lead_ids)} leads for verification",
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
