"""Phase 4 Security: scrypt password hashing, HMAC-SHA256 cookies, RBAC, rate-limit, and audit logs."""

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import AuditLog, User

SESSION_COOKIE_NAME = "hg_session"
SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1


def hash_password(password: str) -> str:
    """Hash password with hashlib.scrypt and random salt: scrypt$n$r$p$salt$hash."""
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=32,
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    hash_b64 = base64.b64encode(dk).decode("ascii")
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt_b64}${hash_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify password against stored scrypt hash using constant-time compare."""
    try:
        scheme, n_s, r_s, p_s, salt_b64, hash_b64 = stored_hash.split("$", 5)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(hash_b64.encode("ascii"))
        dk = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(val: str) -> bytes:
    pad = "=" * ((4 - len(val) % 4) % 4)
    return base64.urlsafe_b64decode((val + pad).encode("ascii"))


def create_session_token(user: User) -> str:
    """Create HMAC-SHA256 signed session token containing user id, role, tv, exp."""
    settings = get_settings()
    exp = int(time.time()) + max(settings.session_ttl_hours, 1) * 3600
    payload = {
        "uid": user.id,
        "usr": user.username,
        "role": user.role,
        "tv": user.token_version,
        "exp": exp,
    }
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(
        settings.effective_auth_secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def verify_session_token(token: str) -> Optional[dict]:
    """Verify HMAC signature and expiry of a session token."""
    settings = get_settings()
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        expected_sig = hmac.new(
            settings.effective_auth_secret.encode("utf-8"),
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


# In-memory login brute-force limiter: max 5 failures per 15 min per (ip, username)
class _LoginRateLimiter:
    MAX_FAILURES = 5
    WINDOW_SECONDS = 900

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._failures: Dict[Tuple[str, str], List[float]] = defaultdict(list)

    def _prune(self, key: Tuple[str, str], now: float) -> None:
        cutoff = now - self.WINDOW_SECONDS
        self._failures[key] = [ts for ts in self._failures[key] if ts > cutoff]

    def is_blocked(self, ip: str, username: str) -> int:
        now = time.time()
        key = (ip, username.lower())
        with self._lock:
            self._prune(key, now)
            attempts = self._failures.get(key, [])
            if len(attempts) >= self.MAX_FAILURES:
                retry_after = int(attempts[0] + self.WINDOW_SECONDS - now)
                return max(1, retry_after)
            return 0

    def record_failure(self, ip: str, username: str) -> None:
        now = time.time()
        key = (ip, username.lower())
        with self._lock:
            self._prune(key, now)
            self._failures[key].append(now)

    def reset(self, ip: str, username: str) -> None:
        with self._lock:
            self._failures.pop((ip, username.lower()), None)


login_rate_limiter = _LoginRateLimiter()


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def record_audit(
    db: Session,
    action: str,
    username: str = "system",
    role: str = "",
    target: str = "",
    ip_address: str = "",
    detail: str = "",
    success: bool = True,
) -> None:
    """Persist an entry into audit_logs without ever recording secrets."""
    db.add(
        AuditLog(
            created_at=datetime.now(timezone.utc),
            username=username,
            role=role,
            action=action,
            target=target,
            ip_address=ip_address,
            detail=detail[:500],
            success=success,
        )
    )


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> Optional[User]:
    """Resolve authenticated User from HttpOnly cookie, or return None."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    payload = verify_session_token(token)
    if not payload:
        return None
    user = db.query(User).filter(User.id == payload.get("uid")).first()
    if user is None or not user.is_active:
        return None
    if user.token_version != payload.get("tv"):
        return None
    return user


def require_auth(user: Optional[User] = Depends(get_optional_user)) -> User:
    """Require an authenticated active user (admin or viewer)."""
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập để tiếp tục.",
        )
    return user


def require_admin(user: User = Depends(require_auth)) -> User:
    """Require authenticated user with 'admin' role."""
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ tài khoản Quản trị (admin) mới được thực hiện thao tác này.",
        )
    return user
