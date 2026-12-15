"""Public Early Access application and status lookup routes."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.early_access import (
    EarlyAccessApplyRequest,
    EarlyAccessApplyResponse,
    EarlyAccessStatusResponse,
)
from app.services.early_access_service import (
    get_public_application_status,
    submit_early_access_application,
)
from app.services.rate_limiter import enforce_rate_limit

router = APIRouter(prefix="/api/early-access", tags=["Early Access"])


@router.post("/apply", response_model=EarlyAccessApplyResponse, status_code=status.HTTP_201_CREATED)
async def apply_for_early_access(
    payload: EarlyAccessApplyRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Submit a public early-access application."""
    client_ip = request.client.host if request.client else "unknown"
    enforce_rate_limit("early_access_apply", client_ip)

    application, status_token = submit_early_access_application(
        db,
        email=str(payload.email),
        full_name=payload.full_name,
        company_name=payload.company_name,
        role=payload.role,
        use_case=payload.use_case,
    )
    return EarlyAccessApplyResponse(
        id=application.id,
        status=application.status,
        message="Your early access request has been received and is pending review.",
        created_at=application.created_at,
        status_token=status_token,
    )


@router.get("/status", response_model=EarlyAccessStatusResponse)
async def check_early_access_status(
    request: Request,
    token: Optional[str] = Query(None, min_length=16, max_length=256),
    db: Session = Depends(get_db),
):
    """Look up minimal application status using an opaque status verification token."""
    client_ip = request.client.host if request.client else "unknown"
    enforce_rate_limit("early_access_status", client_ip)

    if not token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A status verification token is required to check application status.",
        )

    found, app_status, message = get_public_application_status(db, token=token)
    return EarlyAccessStatusResponse(
        found=found,
        status=app_status,
        message=message,
    )
