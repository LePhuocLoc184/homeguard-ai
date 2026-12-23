"""Phase 4 Security: Authentication, first-run Admin setup, logout, and password change."""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import User
from app.schemas import (
    AuthStatusResponse,
    ChangePasswordRequest,
    LoginRequest,
    SetupAdminRequest,
    UserResponse,
)
from app.services.auth_service import (
    SESSION_COOKIE_NAME,
    create_session_token,
    get_client_ip,
    get_optional_user,
    hash_password,
    login_rate_limiter,
    record_audit,
    require_auth,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=max(settings.session_ttl_hours, 1) * 3600,
        path="/",
    )


@router.get("/status", response_model=AuthStatusResponse)
def auth_status(
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> AuthStatusResponse:
    """Return whether initial Admin setup is needed and current login session."""
    needs_setup = db.query(User).count() == 0
    return AuthStatusResponse(
        needs_setup=needs_setup,
        authenticated=user is not None,
        user=UserResponse.model_validate(user) if user else None,
    )


@router.post("/setup", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def setup_first_admin(
    payload: SetupAdminRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> UserResponse:
    """First-run setup: create initial Admin account; permanently locked once any user exists."""
    if db.query(User).count() > 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Hệ thống đã có tài khoản Admin. Không thể khởi tạo lại.",
        )

    admin = User(
        username=payload.username.strip(),
        password_hash=hash_password(payload.password),
        role="admin",
        is_active=True,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(admin)
    db.flush()

    ip = get_client_ip(request)
    record_audit(
        db,
        action="setup_admin",
        username=admin.username,
        role=admin.role,
        target=admin.username,
        ip_address=ip,
        detail="First-run admin account created",
    )
    db.commit()
    db.refresh(admin)

    _set_session_cookie(response, create_session_token(admin))
    return UserResponse.model_validate(admin)


@router.post("/login", response_model=UserResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> UserResponse:
    """Authenticate user with scrypt + rate limiting and set HttpOnly cookie."""
    ip = get_client_ip(request)
    username = payload.username.strip()

    retry_after = login_rate_limiter.is_blocked(ip, username)
    if retry_after > 0:
        record_audit(
            db,
            action="login_blocked",
            username=username,
            target=username,
            ip_address=ip,
            detail=f"Rate limited ({retry_after}s remaining)",
            success=False,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Quá nhiều lần đăng nhập sai. Vui lòng thử lại sau {retry_after} giây.",
        )

    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        login_rate_limiter.record_failure(ip, username)
        record_audit(
            db,
            action="login_failed",
            username=username,
            target=username,
            ip_address=ip,
            detail="Invalid credentials or inactive account",
            success=False,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tên đăng nhập hoặc mật khẩu không đúng.",
        )

    login_rate_limiter.reset(ip, username)
    user.last_login_at = datetime.now(timezone.utc)
    db.add(user)
    record_audit(
        db,
        action="login_success",
        username=user.username,
        role=user.role,
        target=user.username,
        ip_address=ip,
        detail="Logged in",
    )
    db.commit()
    db.refresh(user)

    _set_session_cookie(response, create_session_token(user))
    return UserResponse.model_validate(user)


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> dict:
    """Clear session cookie and record logout."""
    if user is not None:
        record_audit(
            db,
            action="logout",
            username=user.username,
            role=user.role,
            ip_address=get_client_ip(request),
        )
        db.commit()
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"status": "ok"}


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """Change current user's password and rotate token_version to revoke old sessions."""
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu hiện tại không đúng.",
        )
    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1
    db.add(user)
    record_audit(
        db,
        action="change_password",
        username=user.username,
        role=user.role,
        target=user.username,
        ip_address=get_client_ip(request),
        detail="Password changed and previous sessions revoked",
    )
    db.commit()
    db.refresh(user)

    _set_session_cookie(response, create_session_token(user))
    return {"status": "ok", "message": "Đã đổi mật khẩu thành công."}
