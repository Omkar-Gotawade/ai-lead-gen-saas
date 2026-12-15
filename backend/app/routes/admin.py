"""Admin routes for reviewing Early Access applications and managing accounts/quotas."""
import json
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.early_access import EarlyAccessApplication
from app.models.user import User
from app.schemas.early_access import (
    EarlyAccessAdminListItem,
    EarlyAccessAdminListResponse,
    EarlyAccessApproveResponse,
    EarlyAccessRejectRequest,
    EarlyAccessRejectResponse,
)
from app.schemas.usage import (
    AdminAccountDetailResponse,
    AdminAccountItem,
    AdminAccountListResponse,
    AdminAccountStatusUpdateRequest,
    AdminQuotaUpdateRequest,
    UsageSummaryResponse,
)
from app.services.audit_logger import AuditLogger
from app.services.auth import require_admin
from app.services.early_access_service import (
    approve_application,
    list_applications_for_admin,
    reject_application,
    resend_application_invite,
)
from app.services.quota import get_quota_status, update_org_quotas_admin

router = APIRouter(prefix="/api/admin", tags=["Admin"])


@router.get("/early-access", response_model=EarlyAccessAdminListResponse)
async def list_early_access_applications(
    status_filter: Optional[str] = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """List early-access applications with pagination and optional status filtering."""
    items, total = list_applications_for_admin(
        db,
        status_filter=status_filter,
        page=page,
        page_size=page_size,
    )
    return EarlyAccessAdminListResponse(
        items=[EarlyAccessAdminListItem.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/early-access/{application_id}", response_model=EarlyAccessAdminListItem)
async def get_early_access_application(
    application_id: UUID,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Fetch full admin details for a single early-access application."""
    application = (
        db.query(EarlyAccessApplication)
        .filter(EarlyAccessApplication.id == application_id)
        .first()
    )
    if not application:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Early access application not found.",
        )
    return EarlyAccessAdminListItem.model_validate(application)


@router.post("/early-access/{application_id}/approve", response_model=EarlyAccessApproveResponse)
async def approve_early_access_application(
    application_id: UUID,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Approve a pending early-access application and generate a single-use invitation."""
    application, delivery_status, dev_invite_link = approve_application(
        db,
        application_id=application_id,
        admin_user=admin_user,
    )
    return EarlyAccessApproveResponse(
        application=EarlyAccessAdminListItem.model_validate(application),
        delivery_status=delivery_status,
        message="Early access application approved.",
        dev_invite_link=dev_invite_link,
    )


@router.post("/early-access/{application_id}/reject", response_model=EarlyAccessRejectResponse)
async def reject_early_access_application(
    application_id: UUID,
    payload: Optional[EarlyAccessRejectRequest] = None,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Reject a pending early-access application with an optional reason."""
    reason = payload.rejection_reason if payload else None
    application = reject_application(
        db,
        application_id=application_id,
        admin_user=admin_user,
        rejection_reason=reason,
    )
    return EarlyAccessRejectResponse(
        application=EarlyAccessAdminListItem.model_validate(application),
        message="Early access application rejected.",
    )


@router.post("/early-access/{application_id}/resend-invite", response_model=EarlyAccessApproveResponse)
async def resend_early_access_invite(
    application_id: UUID,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Rotate and re-deliver an invitation for an approved, unactivated application."""
    application, delivery_status, dev_invite_link = resend_application_invite(
        db,
        application_id=application_id,
        admin_user=admin_user,
    )
    return EarlyAccessApproveResponse(
        application=EarlyAccessAdminListItem.model_validate(application),
        delivery_status=delivery_status,
        message="Early access invitation rotated and resent.",
        dev_invite_link=dev_invite_link,
    )


@router.get("/accounts", response_model=AdminAccountListResponse)
async def list_accounts_for_admin(
    search: Optional[str] = Query(None, max_length=200),
    status_filter: Optional[str] = Query(None, alias="status"),
    role: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """List user accounts with pagination, search, status, and role filters."""
    query = db.query(User)

    if status_filter is not None:
        normalized_status = status_filter.strip().lower()
        if normalized_status == "active":
            query = query.filter(User.is_active.is_(True))
        elif normalized_status == "suspended":
            query = query.filter(User.is_active.is_(False))
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid status filter. Expected 'active' or 'suspended'.",
            )

    if role is not None:
        normalized_role = role.strip().lower()
        if normalized_role not in {"user", "admin"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid role filter. Expected 'user' or 'admin'.",
            )
        query = query.filter(User.role == normalized_role)

    if search and search.strip():
        escaped = (
            search.strip()
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        term = f"%{escaped}%"
        query = query.filter(
            or_(User.email.ilike(term, escape="\\"), User.full_name.ilike(term, escape="\\"))
        )

    total = query.count()
    items = (
        query.order_by(User.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return AdminAccountListResponse(
        items=[AdminAccountItem.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/accounts/{user_id}", response_model=AdminAccountDetailResponse)
async def get_account_detail_for_admin(
    user_id: UUID,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Return an account summary paired with its real-time quota usage."""
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
    usage = get_quota_status(db, user.id)
    db.commit()
    return AdminAccountDetailResponse(
        account=AdminAccountItem.model_validate(user),
        usage=UsageSummaryResponse(**usage),
    )


@router.get("/accounts/{user_id}/usage", response_model=UsageSummaryResponse)
async def get_account_usage_for_admin(
    user_id: UUID,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Return real-time quota usage and limits for the specified user account."""
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
    usage = get_quota_status(db, user.id)
    db.commit()
    return UsageSummaryResponse(**usage)


@router.patch("/accounts/{user_id}/quotas", response_model=UsageSummaryResponse)
async def update_account_quotas_for_admin(
    user_id: UUID,
    payload: AdminQuotaUpdateRequest,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Update per-account quota limits transactionally with audit logging."""
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")

    updates = {
        k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None
    }
    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one non-null quota field must be provided.",
        )

    try:
        _quota, changes = update_org_quotas_admin(db, user.id, updates, commit=False)
        if changes:
            AuditLogger.log_admin_action(
                "admin_quota_update",
                actor_id=admin_user.id,
                target_user_id=user.id,
                details=json.dumps(changes, sort_keys=True),
            )
        db.commit()
    except Exception:
        db.rollback()
        raise

    usage = get_quota_status(db, user.id)
    return UsageSummaryResponse(**usage)


@router.patch("/accounts/{user_id}/status", response_model=AdminAccountItem)
async def update_account_status_for_admin(
    user_id: UUID,
    payload: AdminAccountStatusUpdateRequest,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Suspend or reactivate a user account transactionally with explicit confirmation."""
    user = db.query(User).filter(User.id == user_id).with_for_update().first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")

    if user.id == admin_user.id and not payload.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Admins cannot suspend their own account.",
        )

    if not payload.is_active and not payload.confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation is required to suspend an account.",
        )

    previous_active = user.is_active
    user.is_active = payload.is_active
    try:
        db.flush()
        AuditLogger.log_admin_action(
            "admin_account_status_update",
            actor_id=admin_user.id,
            target_user_id=user.id,
            details=json.dumps(
                {
                    "previous_is_active": previous_active,
                    "is_active": payload.is_active,
                    "reason": payload.reason,
                },
                sort_keys=True,
            ),
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(user)
    return AdminAccountItem.model_validate(user)
