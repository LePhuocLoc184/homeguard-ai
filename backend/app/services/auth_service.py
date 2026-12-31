"""Phase 4 & 5 Defense-in-Depth Security:
- scrypt password & recovery-code hashing
- Server-tracked UserSession (SHA-256 token hash, Idle Timeout, Sudo/Re-Auth 5m)
- CSRF Double-Submit Cookie + Origin check
- Persistent progressive SQLite IpLockout (5->5m, 10->30m, 15+->2h) + Trusted Proxy IP parsing
- CIDR IP Allowlist for admin/system routes
- Hash-Chained Tamper-Evident Audit Logs + Chain Integrity Verifier
- Signed Expiring Media URLs & Scoped Automation API Tokens
"""

import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import secrets
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import ApiToken, AuditLog, IpLockout, SystemState, User, UserSession

logger = logging.getLogger(__name__)

SESSION_COOKIE_NAME = "hg_session"
CSRF_COOKIE_NAME = "hg_csrf"
SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
_AUDIT_WRITE_LOCK = threading.Lock()
_AUDIT_PG_LOCK_ID = 994211


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=32,
    )
    return (
        f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}$"
        f"{base64.b64encode(salt).decode('ascii')}$"
        f"{base64.b64encode(dk).decode('ascii')}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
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


def create_session_token(user: User, nonce: Optional[str] = None) -> str:
    settings = get_settings()
    exp = int(time.time()) + max(settings.session_ttl_hours, 1) * 3600
    payload = {
        "uid": user.id,
        "usr": user.username,
        "role": user.role,
        "tv": user.token_version,
        "exp": exp,
        "jti": nonce or secrets.token_hex(12),
    }
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(
        settings.effective_auth_secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def verify_session_token(token: str) -> Optional[dict]:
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


# --- Trusted Proxies & CIDR IP Allowlist ---

def _ip_in_cidrs(ip_str: str, cidrs: List[str]) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    for item in cidrs:
        try:
            net = ipaddress.ip_network(item, strict=False)
            if addr in net:
                return True
        except ValueError:
            if ip_str == item:
                return True
    return False


def _is_valid_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def get_client_ip(request: Request) -> str:
    """Resolve real client IP safely behind Tailscale Serve / Docker Bridge / Nginx proxies.

    - Only trusts X-Forwarded-For / X-Real-IP when peer socket IP is in TRUSTED_PROXIES.
    - Walks X-Forwarded-For right-to-left (anti-spoofing) to pick the nearest untrusted hop.
    - When all forwarded hops belong to trusted private/CGNAT meshes (e.g. iPhone Tailscale
      100.x.y.z -> Docker bridge 172.19.0.1), picks the leftmost valid non-loopback client IP
      so different Tailscale/LAN devices never share one login rate-limit bucket.
    """
    peer_ip = request.client.host if request.client else "unknown"
    settings = get_settings()
    trusted = settings.trusted_proxy_list
    if not _ip_in_cidrs(peer_ip, trusted):
        return peer_ip

    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        hops = [h.strip() for h in forwarded.split(",") if h.strip() and _is_valid_ip(h.strip())]
        if hops:
            for hop in reversed(hops):
                if not _ip_in_cidrs(hop, trusted):
                    return hop
            # All hops are within trusted CIDRs (e.g., Tailscale 100.64.0.0/10 -> Docker 172.16/12)
            for hop in hops:
                if not ipaddress.ip_address(hop).is_loopback:
                    return hop
            return hops[0]

    real_ip = (request.headers.get("x-real-ip") or "").strip()
    if real_ip and _is_valid_ip(real_ip):
        return real_ip

    return peer_ip


def enforce_ip_allowlist(request: Request) -> None:
    """Enforce optional ADMIN_IP_ALLOWLIST (CIDR) on sensitive endpoints."""
    settings = get_settings()
    allowlist = settings.admin_ip_allowlist_items
    if not allowlist:
        return
    ip = get_client_ip(request)
    if ip in {"testclient", "unknown"} and not settings.is_production:
        return
    if not _ip_in_cidrs(ip, allowlist):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"IP '{ip}' không nằm trong danh sách ADMIN_IP_ALLOWLIST.",
        )


def parse_device_label(user_agent: str) -> str:
    ua = (user_agent or "").lower()
    os_name = (
        "iPhone/iOS"
        if ("iphone" in ua or "ipad" in ua)
        else "Android"
        if "android" in ua
        else "Windows"
        if "windows" in ua
        else "macOS"
        if "macintosh" in ua
        else "Linux"
        if "linux" in ua
        else "Thiết bị"
    )
    browser = (
        "Edge"
        if "edg/" in ua
        else "Chrome"
        if "chrome/" in ua
        else "Firefox"
        if "firefox/" in ua
        else "Safari"
        if "safari/" in ua
        else "Web/Client"
    )
    return f"{browser} trên {os_name}"


# --- Persistent Progressive Brute-Force Lockout (5->5m, 10->30m, 15+->2h) ---

def check_persistent_lockout(
    db: Session, ip: str, scope: str = "web", username: str = ""
) -> int:
    """Return remaining lock seconds (>0 if blocked, 0 if allowed)."""
    now = datetime.now(timezone.utc)
    rec = (
        db.query(IpLockout)
        .filter(
            IpLockout.ip_address == ip,
            IpLockout.scope == scope,
            IpLockout.username_key == username.lower(),
        )
        .first()
    )
    if rec and rec.locked_until:
        until = _ensure_utc(rec.locked_until)
        if until > now:
            return max(1, int((until - now).total_seconds()))
    return 0


def record_persistent_failure(
    db: Session, ip: str, scope: str = "web", username: str = ""
) -> Tuple[int, int]:
    """Increment failure count and apply progressive lockout: 5->5m, 10->30m, 15+->2h."""
    now = datetime.now(timezone.utc)
    rec = (
        db.query(IpLockout)
        .filter(
            IpLockout.ip_address == ip,
            IpLockout.scope == scope,
            IpLockout.username_key == username.lower(),
        )
        .first()
    )
    if rec is None:
        rec = IpLockout(
            ip_address=ip,
            scope=scope,
            username_key=username.lower(),
            failed_count=0,
            last_failed_at=now,
        )
    else:
        # Reset counter if last failure was > 2 hours ago
        if (now - _ensure_utc(rec.last_failed_at)).total_seconds() > 7200:
            rec.failed_count = 0

    rec.failed_count += 1
    rec.last_failed_at = now

    lock_minutes = 0
    if rec.failed_count >= 15:
        lock_minutes = 120
    elif rec.failed_count >= 10:
        lock_minutes = 30
    elif rec.failed_count >= 5:
        lock_minutes = 5

    if lock_minutes > 0:
        rec.locked_until = now + timedelta(minutes=lock_minutes)

    db.add(rec)
    db.commit()
    return rec.failed_count, lock_minutes


def reset_persistent_lockout(
    db: Session, ip: str, scope: str = "web", username: str = ""
) -> None:
    db.query(IpLockout).filter(
        IpLockout.ip_address == ip,
        IpLockout.scope == scope,
        IpLockout.username_key == username.lower(),
    ).delete()
    db.commit()


# --- Proactive Security Alert (Web Notification Center + Optional Telegram) ---

def notify_security_event(title: str, detail: str) -> None:
    try:
        from app.services.telegram_bot import get_telegram_service

        get_telegram_service().send_text_sync(f"🔐 [CẢNH BÁO BẢO MẬT] {title}\n{detail}")
    except Exception as exc:
        logger.debug("Security alert Telegram notify skipped: %s", exc)
    try:
        from app.database import db_session
        from app.services.notification_service import create_notification

        with db_session() as ndb:
            create_notification(
                ndb,
                category="system",
                severity="red",
                title=f"🔐 {title[:180]}",
                body=detail[:500],
                deep_link="/?tab=system",
                actions=[],
            )
    except Exception as exc:
        logger.debug("Security alert Web Notification skipped: %s", exc)


# --- Hash-Chained Tamper-Evident Audit Logs ---

def compute_audit_hash(prev_hash: str, log: AuditLog) -> str:
    ts_iso = _ensure_utc(log.created_at).isoformat() if log.created_at else ""
    canonical = (
        f"{prev_hash}|{ts_iso}|{log.username}|{log.role}|"
        f"{log.action}|{log.target}|{log.ip_address}|{log.detail}|{int(bool(log.success))}"
    )
    return sha256_hex(canonical)


def record_audit(
    db: Session,
    action: str,
    username: str = "system",
    role: str = "",
    target: str = "",
    ip_address: str = "",
    detail: str = "",
    success: bool = True,
) -> AuditLog:
    """Append a hash-chained entry to audit_logs safely under concurrent load."""
    with _AUDIT_WRITE_LOCK:
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            db.execute(text(f"SELECT pg_advisory_xact_lock({_AUDIT_PG_LOCK_ID})"))
        last = db.query(AuditLog).order_by(AuditLog.id.desc()).first()
        prev_hash = last.entry_hash if (last and last.entry_hash) else "GENESIS"
        entry = AuditLog(
            created_at=datetime.now(timezone.utc),
            username=username,
            role=role,
            action=action,
            target=target,
            ip_address=ip_address,
            detail=detail[:500],
            success=success,
            prev_hash=prev_hash,
        )
        entry.entry_hash = compute_audit_hash(prev_hash, entry)
        db.add(entry)
        db.flush()
        return entry


def verify_audit_chain(db: Session) -> dict:
    """Verify SHA-256 hash chain across all audit_logs rows to detect tampering/deletions."""
    logs = db.query(AuditLog).order_by(AuditLog.id.asc()).all()
    prev_hash = "GENESIS"
    for idx, row in enumerate(logs):
        expected = compute_audit_hash(prev_hash, row)
        if row.prev_hash != prev_hash or not hmac.compare_digest(row.entry_hash or "", expected):
            return {
                "valid": False,
                "checked_count": idx + 1,
                "total_count": len(logs),
                "broken_at_id": row.id,
            }
        prev_hash = row.entry_hash
    return {
        "valid": True,
        "checked_count": len(logs),
        "total_count": len(logs),
        "broken_at_id": None,
        "head_hash": prev_hash,
    }


# --- Signed Expiring Media URLs ---

def sign_media_url(storage_url: Optional[str], ttl_seconds: Optional[int] = None) -> Optional[str]:
    """Attach expiring HMAC-SHA256 `?exp=...&sig=...` parameters to a `/storage/...` URL."""
    if not storage_url:
        return storage_url
    clean_path = storage_url.split("?", 1)[0]
    if not clean_path.startswith("/storage/"):
        return storage_url

    settings = get_settings()
    ttl = max(60, ttl_seconds if ttl_seconds is not None else settings.signed_media_ttl_seconds)
    # Quantize expiration to half-TTL buckets so identical paths keep identical URLs
    # across rapid dashboard refreshes and hit browser HTTP image cache cleanly.
    bucket = max(60, ttl // 2)
    exp = ((int(time.time()) // bucket) + 2) * bucket
    subpath = clean_path[len("/storage/") :]
    msg = f"{subpath}:{exp}".encode("utf-8")
    sig = hmac.new(
        settings.effective_auth_secret.encode("utf-8"), msg, hashlib.sha256
    ).hexdigest()[:32]
    return f"{clean_path}?exp={exp}&sig={sig}"


def verify_media_signature(subpath: str, exp: Optional[int], sig: Optional[str]) -> bool:
    if not exp or not sig:
        return False
    if int(exp) < int(time.time()):
        return False
    settings = get_settings()
    norm_sub = urllib.parse.unquote(subpath).lstrip("/")
    msg = f"{norm_sub}:{int(exp)}".encode("utf-8")
    expected = hmac.new(
        settings.effective_auth_secret.encode("utf-8"), msg, hashlib.sha256
    ).hexdigest()[:32]
    return hmac.compare_digest(sig, expected)


# --- Session, Idle Timeout, CSRF & Sudo Re-Auth Dependencies ---

def _verify_csrf_if_mutating(request: Request) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    path = request.url.path
    if path in {"/api/auth/login", "/api/auth/setup", "/api/auth/logout"}:
        return

    settings = get_settings()
    origin = request.headers.get("origin")
    if origin:
        allowed = set(settings.allowed_origin_list)
        if not settings.is_production:
            allowed.update({"http://testserver", "http://127.0.0.1:8000", "http://127.0.0.1:5173"})
        if origin.rstrip("/") not in {a.rstrip("/") for a in allowed}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Origin không hợp lệ (CSRF protection).",
            )

    cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME) or ""
    header_csrf = request.headers.get("X-CSRF-Token") or ""
    if not cookie_csrf or not header_csrf or not hmac.compare_digest(cookie_csrf, header_csrf):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Thiếu hoặc sai mã X-CSRF-Token. Vui lòng tải lại trang.",
        )


def resolve_user_and_session(
    request: Request, db: Session
) -> Tuple[Optional[User], Optional[UserSession]]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None, None
    payload = verify_session_token(token)
    if not payload:
        return None, None

    user = db.query(User).filter(User.id == payload.get("uid")).first()
    if user is None or not user.is_active or user.token_version != payload.get("tv"):
        return None, None

    tok_hash = sha256_hex(token)
    sess = db.query(UserSession).filter(UserSession.token_hash == tok_hash).first()
    now = datetime.now(timezone.utc)

    if sess is not None:
        if sess.revoked_at is not None or _ensure_utc(sess.expires_at) < now:
            return None, None

        state = db.query(SystemState).filter(SystemState.id == 1).first()
        idle_mins = (
            state.session_idle_timeout_minutes
            if state and state.session_idle_timeout_minutes
            else get_settings().session_idle_timeout_minutes
        )
        if (now - _ensure_utc(sess.last_seen_at)).total_seconds() > (max(5, idle_mins) * 60):
            sess.revoked_at = now
            db.add(sess)
            db.commit()
            return None, None

        # Throttle DB write on last_seen_at to once per 30s to keep SQLite light
        if (now - _ensure_utc(sess.last_seen_at)).total_seconds() >= 30:
            sess.last_seen_at = now
            db.add(sess)
            db.commit()

    return user, sess


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> Optional[User]:
    user, _sess = resolve_user_and_session(request, db)
    return user


def require_auth(request: Request, db: Session = Depends(get_db)) -> User:
    user, _sess = resolve_user_and_session(request, db)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã hết hạn hoặc chưa đăng nhập.",
        )
    _verify_csrf_if_mutating(request)
    return user


def require_admin(request: Request, user: User = Depends(require_auth)) -> User:
    enforce_ip_allowlist(request)
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ tài khoản Quản trị (admin) mới được thực hiện thao tác này.",
        )
    return user


def is_sudo_active(sess: Optional[UserSession]) -> Tuple[bool, Optional[datetime]]:
    if sess is None or sess.sudo_until is None:
        return False, None
    until = _ensure_utc(sess.sudo_until)
    if until > datetime.now(timezone.utc):
        return True, until
    return False, None


def require_sudo(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> User:
    """Require recent Re-Auth (Sudo mode within 5 minutes) for sensitive actions."""
    _u, sess = resolve_user_and_session(request, db)
    active, _until = is_sudo_active(sess)
    if not active:
        raise HTTPException(
            status_code=status.HTTP_428_PRECONDITION_REQUIRED,
            detail="SUDO_REQUIRED: Vui lòng xác thực lại mật khẩu / mã 2FA để tiếp tục.",
        )
    return admin


def verify_scoped_api_token(db: Session, bearer_header: Optional[str], required_scope: str) -> ApiToken:
    """Validate `Authorization: Bearer hgk_...` scoped token for automation hooks."""
    if not bearer_header or not bearer_header.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization: Bearer <token>",
        )
    raw_token = bearer_header[7:].strip()
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Empty token")

    tok_hash = sha256_hex(raw_token)
    rec = db.query(ApiToken).filter(ApiToken.token_hash == tok_hash).first()
    now = datetime.now(timezone.utc)

    if rec is None or rec.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or revoked API token")
    if rec.expires_at is not None and _ensure_utc(rec.expires_at) < now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API token expired")

    try:
        scopes = json.loads(rec.scopes_json or "[]")
    except (ValueError, TypeError):
        scopes = []

    if required_scope not in scopes and "*" not in scopes:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Token lacks required scope '{required_scope}'",
        )

    rec.last_used_at = now
    db.add(rec)
    db.commit()
    return rec
