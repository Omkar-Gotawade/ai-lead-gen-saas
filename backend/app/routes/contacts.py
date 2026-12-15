from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from uuid import UUID

from ..database import get_db
from ..models.lead import Lead
from ..schemas.lead import LeadResponse
from ..services.auth import get_current_user

router = APIRouter(prefix="/api/contacts", tags=["contacts"])

@router.get("/{id}", response_model=LeadResponse)
async def get_contact(
    id: UUID, 
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    contact = db.query(Lead).filter(
        Lead.id == id,
        Lead.org_id == current_user.id,
    ).first()
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    return contact
