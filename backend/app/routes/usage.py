"""User usage and quota visibility routes (Phase C4)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.schemas.usage import UsageSummaryResponse
from app.services.auth import get_current_user
from app.services.quota import get_quota_status

router = APIRouter(prefix="/api/usage", tags=["usage"])


@router.get("/me", response_model=UsageSummaryResponse)
async def get_my_usage(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return real database-backed quota limits and usage for the authenticated user."""
    summary = get_quota_status(db, current_user.id)
    db.commit()
    return UsageSummaryResponse(**summary)
