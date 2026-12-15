from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from uuid import UUID
from typing import List

from ..database import get_db
from ..models.company import Company
from ..models.lead import Lead
from ..schemas.company import CompanyResponse
from ..schemas.lead import LeadResponse
from ..services.auth import get_current_user

router = APIRouter(prefix="/api/companies", tags=["companies"])

@router.get("/{id}", response_model=CompanyResponse)
async def get_company(
    id: UUID, 
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    company = (
        db.query(Company)
        .join(Lead, Lead.company_id == Company.id)
        .filter(Company.id == id, Lead.org_id == current_user.id)
        .first()
    )
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    return company

@router.get("/{id}/contacts", response_model=List[LeadResponse])
async def get_company_contacts(
    id: UUID, 
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    contacts = db.query(Lead).filter(
        Lead.company_id == id,
        Lead.org_id == current_user.id,
    ).all()
    return contacts
