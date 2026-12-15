"""Authentication routes."""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..config import settings
from ..database import get_db
from ..schemas.early_access import AcceptInviteRequest, RegistrationConfigResponse
from ..schemas.user import UserCreate, UserLogin, UserResponse, Token, UserProfileUpdate, UserProfileResponse, PasswordChange, RefreshTokenRequest
from ..services.auth import AuthService, get_current_user
from ..services.early_access_service import accept_early_access_invite
from ..services.rate_limiter import enforce_rate_limit, get_client_ip
from ..services.validation import normalize_email, sanitize_text
from ..models.user import User

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.get("/registration-config", response_model=RegistrationConfigResponse)
async def get_registration_config():
    """Return public registration mode flags."""
    return RegistrationConfigResponse(
        open_registration_enabled=settings.OPEN_REGISTRATION_ENABLED,
        early_access_only=settings.EARLY_ACCESS_ONLY,
    )


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(user_data: UserCreate, db: Session = Depends(get_db)):
    """
    Register a new user.
    
    Args:
        user_data: User registration data
        db: Database session
        
    Returns:
        UserResponse: Created user information
        
    Raises:
        HTTPException: If registration is gated or email already exists
    """
    if not settings.OPEN_REGISTRATION_ENABLED or settings.EARLY_ACCESS_ONLY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Open registration is disabled during early access. Please request access or use an invitation link.",
        )

    auth_service = AuthService(db)
    
    # Check if user already exists
    existing_user = auth_service.get_user_by_email(user_data.email)
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    
    # Create new user
    user = auth_service.create_user(user_data)
    return user


@router.post("/accept-invite", response_model=Token, status_code=status.HTTP_201_CREATED)
async def accept_invite(
    payload: AcceptInviteRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Accept an early-access invitation token and activate a new user account."""
    client_ip = get_client_ip(request)
    enforce_rate_limit("accept_invite", client_ip)
    return accept_early_access_invite(
        db,
        raw_token=payload.token,
        password=payload.password,
        password_confirm=payload.password_confirm,
    )


@router.post("/login", response_model=Token)
async def login(credentials: UserLogin, request: Request, db: Session = Depends(get_db)):
    """
    Login and receive JWT token.
    
    Args:
        credentials: User login credentials
        request: HTTP request for trusted client IP extraction
        db: Database session
        
    Returns:
        Token: JWT access token
        
    Raises:
        HTTPException: If credentials are invalid
    """
    auth_service = AuthService(db)
    client_ip = get_client_ip(request)
    normalized_email = normalize_email(str(credentials.email)) or "unknown"
    enforce_rate_limit("login_ip", client_ip)
    enforce_rate_limit("login_ip_account", f"{client_ip}:{normalized_email}")
    enforce_rate_limit("login_account", normalized_email)
    
    # Authenticate user
    user = auth_service.authenticate_user(credentials.email, credentials.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not getattr(user, "is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is suspended or inactive",
        )
    
    # Create access token
    access_token = auth_service.create_access_token(data={"sub": user.email})
    refresh_token = auth_service.create_refresh_token(data={"sub": user.email})
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "user_id": str(user.id)
    }


@router.post("/refresh", response_model=Token)
async def refresh_token(payload: RefreshTokenRequest, db: Session = Depends(get_db)):
    """Issue a new access token using a valid refresh token."""
    auth_service = AuthService(db)
    try:
        decoded = auth_service.decode_token(payload.refresh_token)
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    if decoded.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token type")

    email = decoded.get("sub")
    if not email:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token payload")

    user = auth_service.get_user_by_email(email)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    if not getattr(user, "is_active", True):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is suspended or inactive")

    access_token = auth_service.create_access_token(data={"sub": user.email})
    new_refresh_token = auth_service.create_refresh_token(data={"sub": user.email})
    return {
        "access_token": access_token,
        "refresh_token": new_refresh_token,
        "token_type": "bearer",
        "user_id": str(user.id),
    }


@router.get("/me", response_model=UserResponse)
async def get_current_user_info(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get current authenticated user information.
    
    Returns:
        UserResponse: Current user information
    """
    return current_user


@router.put("/profile", response_model=UserProfileResponse)
async def update_profile(
    profile_data: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update current user profile, requiring current password for email changes."""
    auth_service = AuthService(db)
    email_changed = False

    if profile_data.email is not None:
        normalized_new_email = normalize_email(str(profile_data.email))
        normalized_current_email = normalize_email(current_user.email)
        if not normalized_new_email:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Valid email address is required",
            )
        if normalized_new_email != normalized_current_email:
            if not profile_data.current_password:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Current password is required to change your email address",
                )
            if not auth_service.verify_password(profile_data.current_password, current_user.hashed_password):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Incorrect current password",
                )
            existing_user = auth_service.get_user_by_email(normalized_new_email)
            if existing_user and existing_user.id != current_user.id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Email already in use",
                )
            current_user.email = normalized_new_email
            email_changed = True

    if profile_data.full_name is not None:
        current_user.full_name = sanitize_text(profile_data.full_name, max_len=255)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already in use",
        )
    db.refresh(current_user)
    return UserProfileResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        role=current_user.role,
        is_active=current_user.is_active,
        created_at=current_user.created_at,
        reauthentication_required=email_changed,
        message=(
            "Email updated. Please log in again with your new email address."
            if email_changed
            else "Profile updated successfully."
        ),
    )


@router.post("/change-password", status_code=status.HTTP_200_OK)
async def change_password(
    password_data: PasswordChange,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Change user password.
    
    Args:
        password_data: Old and new password
        current_user: Current authenticated user
        db: Database session
        
    Returns:
        Success message
        
    Raises:
        HTTPException: If old password is incorrect
    """
    auth_service = AuthService(db)
    
    # Verify old password
    if not auth_service.verify_password(password_data.old_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incorrect current password"
        )
    
    # Hash and update new password
    current_user.hashed_password = auth_service.get_password_hash(password_data.new_password)
    db.commit()
    
    return {"message": "Password changed successfully"}
