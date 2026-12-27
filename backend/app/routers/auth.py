"""Phase 4 & 5 Security Router:
- First-run Admin setup, Login with 2FA TOTP / Recovery Code + Persistent Progressive Lockout
- Server-tracked UserSession, Idle Timeout, Active Device Management
- 5-Minute Sudo / Re-Auth Mode, CSRF Double-Submit Cookie, 2FA Setup/Enable/Disable
"""

import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import User, UserSession
from app.schemas import (
    AuthStatusResponse,
    ChangePasswordRequest,
    LoginRequest,
    LoginResponse,
    ReAuthRequest,
    SessionInfoResponse,
    SetupAdminRequest,
    TotpEnableResponse,
    TotpSetupResponse,
    TotpVerifyRequest,
    UserResponse,
)
from app.services.auth_service import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    check_persistent_lockout,
    create_session_token,
    get_client_ip,
    get_optional_user,
    hash_password,
    is_sudo_active,
    notify_security_event,
    parse_device_label,
    record_audit,
    record_persistent_failure,
    require_auth,
    require_sudo,
    reset_persistent_lockout,
    resolve_user_and_session,
    sha256_hex,
    verify_password,
)
from app.services.crypto_service import decrypt_secret, encrypt_secret
from app.services.totp_service import (
    build_otpauth_uri,
    generate_qr_matrix,
    generate_qr_svg,
    generate_recovery_codes,
    generate_totp_secret,
    verify_totp_code,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_auth_cookies(response: Response, session_token: str, csrf_token: str) -> None:
    settings = get_settings()
    max_age = max(settings.session_ttl_hours, 1) * 3600
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=max_age,
        path="/",
    )


def _create_tracked_session(
    db: Session,
    request: Request,
    response: Response,
    user: User,
    grant_initial_sudo: bool = False,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    token = create_session_token(user)
    csrf_token = secrets.token_urlsafe(24)
    ip = get_client_ip(request)
    ua = (request.headers.get("user-agent") or "")[:250]

    # Check if this IP has ever logged in for this user (for new-device alert)
    seen_ip_before = (
        db.query(UserSession)
        .filter(UserSession.user_id == user.id, UserSession.ip_address == ip)
        .first()
        is not None
    )

    sess = UserSession(
        token_hash=sha256_hex(token),
        user_id=user.id,
        ip_address=ip,
        user_agent=ua,
        device_label=parse_device_label(ua),
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(hours=max(settings.session_ttl_hours, 1)),
        sudo_until=(now + timedelta(minutes=settings.sudo_ttl_minutes)) if grant_initial_sudo else None,
    )
    db.add(sess)
    _set_auth_cookies(response, token, csrf_token)

    if not seen_ip_before and ip not in {"127.0.0.1", "::1", "testclient"}:
        notify_security_event(
            "Đăng nhập từ IP / thiết bị mới",
            f"Tài khoản: {user.username} ({user.role}) | IP: {ip} | Thiết bị: {sess.device_label}",
        )

    return csrf_token


def _verify_otp_or_recovery(db: Session, user: User, code: str) -> bool:
    secret = decrypt_secret(user.totp_secret_enc)
    if secret and verify_totp_code(secret, code):
        return True

    # Check one-time recovery codes (format XXXX-XXXX)
    norm_code = (code or "").strip().upper()
    if len(norm_code) >= 8:
        try:
            hashes: List[str] = json.loads(user.recovery_codes_json or "[]")
        except (ValueError, TypeError):
            hashes = []
        for idx, h in enumerate(hashes):
            if verify_password(norm_code, h):
                # Consume one-time recovery code
                hashes.pop(idx)
                user.recovery_codes_json = json.dumps(hashes)
                db.add(user)
                return True
    return False


@router.get("/status", response_model=AuthStatusResponse)
def auth_status(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthStatusResponse:
    needs_setup = db.query(User).count() == 0
    user, sess = resolve_user_and_session(request, db)
    sudo_on, sudo_until = is_sudo_active(sess)

    csrf_token = request.cookies.get(CSRF_COOKIE_NAME)
    if user is not None and not csrf_token:
        settings = get_settings()
        csrf_token = secrets.token_urlsafe(24)
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=csrf_token,
            httponly=False,
            samesite="lax",
            secure=settings.cookie_secure,
            max_age=max(settings.session_ttl_hours, 1) * 3600,
            path="/",
        )

    settings = get_settings()
    return AuthStatusResponse(
        needs_setup=needs_setup,
        authenticated=user is not None,
        sudo_active=sudo_on,
        sudo_until=sudo_until,
        csrf_token=csrf_token if user else None,
        telegram_ui_hidden=bool(settings.telegram_ui_hidden),
        user=UserResponse.model_validate(user) if user else None,
    )


@router.post("/setup", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def setup_first_admin(
    payload: SetupAdminRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> UserResponse:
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

    _create_tracked_session(db, request, response, admin, grant_initial_sudo=True)
    record_audit(
        db,
        action="setup_admin",
        username=admin.username,
        role=admin.role,
        target=admin.username,
        ip_address=get_client_ip(request),
        detail="First-run admin account created",
    )
    db.commit()
    db.refresh(admin)
    return UserResponse.model_validate(admin)


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> LoginResponse:
    ip = get_client_ip(request)
    username = payload.username.strip()

    retry_after = check_persistent_lockout(db, ip, scope="web", username=username)
    if retry_after > 0:
        record_audit(
            db,
            action="login_blocked",
            username=username,
            target=username,
            ip_address=ip,
            detail=f"Progressive lockout active ({retry_after}s left)",
            success=False,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Tài khoản/IP tạm khóa do đăng nhập sai nhiều lần. Thử lại sau {retry_after} giây.",
        )

    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        fails, lock_mins = record_persistent_failure(db, ip, scope="web", username=username)
        record_audit(
            db,
            action="login_failed",
            username=username,
            target=username,
            ip_address=ip,
            detail=f"Invalid credentials (fail #{fails})",
            success=False,
        )
        db.commit()
        if lock_mins > 0:
            notify_security_event(
                "Khóa đăng nhập Web do sai mật khẩu liên tiếp",
                f"User thử: {username} | IP: {ip} | Sai {fails} lần -> khóa {lock_mins} phút.",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tên đăng nhập hoặc mật khẩu không đúng.",
        )

    # 2FA TOTP check if enabled
    if user.totp_enabled:
        if not payload.otp_code:
            return LoginResponse(requires_2fa=True, user=None, csrf_token=None)
        if not _verify_otp_or_recovery(db, user, payload.otp_code):
            fails, lock_mins = record_persistent_failure(db, ip, scope="web", username=username)
            record_audit(
                db,
                action="login_2fa_failed",
                username=username,
                role=user.role,
                target=username,
                ip_address=ip,
                detail=f"Invalid 2FA code (fail #{fails})",
                success=False,
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Mã xác thực 2FA hoặc mã khôi phục không đúng.",
            )

    reset_persistent_lockout(db, ip, scope="web", username=username)
    user.last_login_at = datetime.now(timezone.utc)
    db.add(user)
    csrf_token = _create_tracked_session(db, request, response, user)
    record_audit(
        db,
        action="login_success",
        username=user.username,
        role=user.role,
        target=user.username,
        ip_address=ip,
        detail="2FA verified" if user.totp_enabled else "Password verified",
    )
    db.commit()
    db.refresh(user)
    return LoginResponse(
        requires_2fa=False,
        user=UserResponse.model_validate(user),
        csrf_token=csrf_token,
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    user, sess = resolve_user_and_session(request, db)
    if sess is not None:
        sess.revoked_at = datetime.now(timezone.utc)
        db.add(sess)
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
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")
    return {"status": "ok"}


@router.post("/reauth")
def sudo_reauth(
    payload: ReAuthRequest,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """Elevate current session into Sudo Mode for 5 minutes via password or 2FA code."""
    _u, sess = resolve_user_and_session(request, db)
    if sess is None:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ.")

    verified = False
    if user.totp_enabled and payload.otp_code:
        verified = _verify_otp_or_recovery(db, user, payload.otp_code)
    if not verified and payload.password:
        verified = verify_password(payload.password, user.password_hash)

    if not verified:
        record_audit(
            db,
            action="sudo_failed",
            username=user.username,
            role=user.role,
            ip_address=get_client_ip(request),
            success=False,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Mật khẩu hoặc mã 2FA không đúng.",
        )

    settings = get_settings()
    sess.sudo_until = datetime.now(timezone.utc) + timedelta(minutes=settings.sudo_ttl_minutes)
    db.add(sess)
    record_audit(
        db,
        action="sudo_elevated",
        username=user.username,
        role=user.role,
        ip_address=get_client_ip(request),
        detail=f"{settings.sudo_ttl_minutes}m window",
    )
    db.commit()
    return {"sudo_active": True, "sudo_until": sess.sudo_until}


@router.post("/2fa/setup", response_model=TotpSetupResponse)
def setup_2fa(
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> TotpSetupResponse:
    """Generate pending TOTP secret + inline QR SVG for Authenticator enrollment."""
    secret = generate_totp_secret()
    user.totp_secret_enc = encrypt_secret(secret)
    db.add(user)
    db.commit()

    uri = build_otpauth_uri(secret, username=user.username)
    qr_svg = generate_qr_svg(uri)
    qr_matrix = generate_qr_matrix(uri)
    return TotpSetupResponse(
        secret=secret,
        otpauth_uri=uri,
        qr_svg=qr_svg,
        qr_matrix=qr_matrix,
    )


@router.post("/2fa/enable", response_model=TotpEnableResponse)
def enable_2fa(
    payload: TotpVerifyRequest,
    request: Request,
    response: Response,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> TotpEnableResponse:
    """Confirm 6-digit code to activate 2FA, rotate session ID (prevent fixation), and issue 8 recovery codes."""
    secret = decrypt_secret(user.totp_secret_enc)
    if not secret:
        raise HTTPException(status_code=400, detail="Vui lòng bấm Khởi tạo mã QR trước.")
    if not verify_totp_code(secret, payload.code):
        raise HTTPException(status_code=400, detail="Mã 6 số không khớp. Kiểm tra giờ điện thoại.")

    raw_codes = generate_recovery_codes(8)
    hashed_codes = [hash_password(c) for c in raw_codes]
    user.totp_enabled = True
    user.recovery_codes_json = json.dumps(hashed_codes)
    db.add(user)

    # Rotate current session to prevent session fixation after elevating security posture
    _u, old_sess = resolve_user_and_session(request, db)
    if old_sess is not None:
        old_sess.revoked_at = datetime.now(timezone.utc)
        db.add(old_sess)
    _create_tracked_session(db, request, response, user, grant_initial_sudo=True)

    record_audit(
        db,
        action="enable_2fa",
        username=user.username,
        role=user.role,
        target=user.username,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return TotpEnableResponse(totp_enabled=True, recovery_codes=raw_codes)


@router.post("/2fa/disable")
def disable_2fa(
    request: Request,
    user: User = Depends(require_sudo),
    db: Session = Depends(get_db),
) -> dict:
    """Disable 2FA (requires Sudo Re-Auth and triggers Telegram security alert)."""
    user.totp_enabled = False
    user.totp_secret_enc = None
    user.recovery_codes_json = "[]"
    db.add(user)
    ip = get_client_ip(request)
    record_audit(
        db,
        action="disable_2fa",
        username=user.username,
        role=user.role,
        target=user.username,
        ip_address=ip,
    )
    db.commit()
    notify_security_event(
        "Đã TẮT xác thực 2 lớp (2FA)",
        f"Tài khoản: {user.username} | IP: {ip}",
    )
    return {"totp_enabled": False}


@router.get("/sessions", response_model=List[SessionInfoResponse])
def list_active_sessions(
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> List[SessionInfoResponse]:
    _u, current_sess = resolve_user_and_session(request, db)
    now = datetime.now(timezone.utc)
    rows = (
        db.query(UserSession)
        .filter(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.last_seen_at.desc())
        .all()
    )
    return [
        SessionInfoResponse(
            id=r.id,
            ip_address=r.ip_address,
            device_label=r.device_label,
            created_at=r.created_at,
            last_seen_at=r.last_seen_at,
            expires_at=r.expires_at,
            is_current=(current_sess is not None and r.id == current_sess.id),
        )
        for r in rows
    ]


@router.delete("/sessions/{session_id}")
def revoke_session(
    session_id: int,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    sess = (
        db.query(UserSession)
        .filter(UserSession.id == session_id, UserSession.user_id == user.id)
        .first()
    )
    if sess is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên đăng nhập.")
    sess.revoked_at = datetime.now(timezone.utc)
    db.add(sess)
    record_audit(
        db,
        action="revoke_session",
        username=user.username,
        role=user.role,
        target=f"session:{session_id}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"status": "revoked"}


@router.post("/sessions/revoke-others")
def revoke_other_sessions(
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    _u, current_sess = resolve_user_and_session(request, db)
    now = datetime.now(timezone.utc)
    q = db.query(UserSession).filter(
        UserSession.user_id == user.id, UserSession.revoked_at.is_(None)
    )
    if current_sess is not None:
        q = q.filter(UserSession.id != current_sess.id)
    count = 0
    for s in q.all():
        s.revoked_at = now
        db.add(s)
        count += 1
    record_audit(
        db,
        action="revoke_other_sessions",
        username=user.username,
        role=user.role,
        target=f"{count} sessions",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"revoked_count": count}


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu hiện tại không đúng.",
        )
    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1
    now = datetime.now(timezone.utc)
    for s in db.query(UserSession).filter(UserSession.user_id == user.id, UserSession.revoked_at.is_(None)).all():
        s.revoked_at = now
        db.add(s)

    db.add(user)
    csrf_token = _create_tracked_session(db, request, response, user, grant_initial_sudo=True)
    record_audit(
        db,
        action="change_password",
        username=user.username,
        role=user.role,
        target=user.username,
        ip_address=get_client_ip(request),
        detail="Password changed and old sessions revoked",
    )
    db.commit()
    return {"status": "ok", "message": "Đã đổi mật khẩu thành công.", "csrf_token": csrf_token}
