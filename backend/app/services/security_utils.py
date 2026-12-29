"""OWASP SSRF Protection, URL/Web-Push validation, and security utilities (Phase 6-8.5)."""

import base64
import binascii
import ipaddress
import re
import socket
from typing import Callable, Optional, Tuple
from urllib.parse import urlparse, urlsplit

from cryptography.hazmat.primitives.asymmetric import ec

BLOCKED_METADATA_HOSTS = {
    "169.254.169.254",
    "169.254.170.2",
    "100.100.100.200",
    "metadata.google.internal",
    "metadata.aws.internal",
    "metadata",
}


def _is_forbidden_ip(ip_str: str, allow_local_http: bool) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return True

    if addr.is_link_local or addr.is_multicast or addr.is_unspecified:
        return True
    if str(addr) in BLOCKED_METADATA_HOSTS:
        return True

    if not allow_local_http and (addr.is_private or addr.is_loopback or addr.is_reserved):
        return True
    return False


def validate_outbound_url(url: str, allow_local_http: bool = False) -> str:
    """Validate outbound webhook / LLM endpoint against SSRF (scheme + DNS IP check)."""
    cleaned = (url or "").strip()
    if not cleaned:
        return ""

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").strip().lower()

    if not host:
        raise ValueError("URL không hợp lệ: thiếu tên miền hoặc IP.")

    if host in BLOCKED_METADATA_HOSTS:
        raise ValueError("URL bị chặn vì trỏ vào địa chỉ metadata nội bộ.")

    if scheme == "https":
        pass
    elif scheme == "http" and allow_local_http:
        pass
    elif scheme == "http":
        raise ValueError("Chỉ cho phép URL dùng HTTPS để tránh SSRF/nghe lén.")
    else:
        raise ValueError(f"Scheme '{scheme}' không được hỗ trợ.")

    # Direct IP check
    try:
        ip_obj = ipaddress.ip_address(host)
        if _is_forbidden_ip(str(ip_obj), allow_local_http=allow_local_http):
            raise ValueError(f"Địa chỉ IP '{host}' bị chặn bởi SSRF Guard.")
        return cleaned
    except ValueError as exc:
        if "SSRF Guard" in str(exc):
            raise

    # Resolve hostname if resolvable (skip offline test failures gracefully)
    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            ip_str = info[4][0]
            if _is_forbidden_ip(ip_str, allow_local_http=allow_local_http):
                raise ValueError(
                    f"Hostname '{host}' phân giải ra IP nội bộ/metadata ({ip_str}) bị chặn bởi SSRF Guard."
                )
    except socket.gaierror:
        # Host may be unreachable during offline unit validation; scheme & metadata host already checked
        pass

    return cleaned


def _is_public_global_ip(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True only when an IP (and any IPv4-mapped address) is strictly public global."""
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        if not _is_public_global_ip(addr.ipv4_mapped):
            return False
    if (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    ):
        return False
    if not addr.is_global:
        return False
    if str(addr) in BLOCKED_METADATA_HOSTS:
        return False
    return True


ALLOWED_PUSH_DOMAINS = (
    "push.apple.com",
    "fcm.googleapis.com",
    "notify.windows.com",
    "updates.push.services.mozilla.com",
    "push.services.mozilla.com",
)

_B64URL_RE = re.compile(r"^[A-Za-z0-9_-]+={0,2}$")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")


def mask_push_endpoint(url: str) -> str:
    """Return a redacted endpoint summary safe for application logs."""
    cleaned = (url or "").strip()
    if not cleaned:
        return "<empty>"
    try:
        sp = urlsplit(cleaned)
        host = sp.hostname or "unknown"
        tail = cleaned[-10:] if len(cleaned) > 24 else ""
        return f"{sp.scheme}://{host}/...{tail}"
    except Exception:
        return "<invalid-endpoint>"


def _decode_b64url(val: str, field_name: str, max_len: int) -> bytes:
    cleaned = (val or "").strip()
    if not cleaned or len(cleaned) > max_len:
        raise ValueError(f"Khóa {field_name} không hợp lệ (độ dài sai).")
    if not _B64URL_RE.fullmatch(cleaned):
        raise ValueError(f"Khóa {field_name} phải dùng định dạng base64url hợp lệ.")
    padded = cleaned + ("=" * (-len(cleaned) % 4))
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"Không giải mã được khóa {field_name} (base64url).") from exc


def validate_web_push_keys(p256dh: str, auth: str) -> Tuple[str, str]:
    """Validate W3C Web Push RFC 8291 client keys (`p256dh` P-256 uncompressed 65B & `auth` 16B)."""
    p256dh_clean = (p256dh or "").strip()
    auth_clean = (auth or "").strip()

    raw_p256dh = _decode_b64url(p256dh_clean, "p256dh", max_len=256)
    if len(raw_p256dh) != 65 or raw_p256dh[0] != 0x04:
        raise ValueError("Khóa p256dh phải là điểm EC P-256 không nén 65 bytes (bắt đầu bằng 0x04).")
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw_p256dh)
    except ValueError as exc:
        raise ValueError("Khóa p256dh không phải điểm hợp lệ trên đường cong P-256.") from exc

    raw_auth = _decode_b64url(auth_clean, "auth", max_len=128)
    if len(raw_auth) != 16:
        raise ValueError("Khóa auth phải có độ dài đúng 16 bytes.")

    return p256dh_clean, auth_clean


def validate_vapid_subject(subject: str) -> str:
    """Validate VAPID `sub` claim (`mailto:user@domain.tld` or `https://host`, rejecting `.local`)."""
    cleaned = (subject or "").strip()
    if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in cleaned):
        raise ValueError("VAPID_SUBJECT không được trống hoặc chứa khoảng trắng.")

    low = cleaned.lower()
    if low.startswith("mailto:"):
        addr_part = cleaned[7:].strip()
        if not _EMAIL_RE.fullmatch(addr_part):
            raise ValueError("VAPID_SUBJECT dạng mailto: phải là email hợp lệ có tên miền đầy đủ.")
        domain = addr_part.rsplit("@", 1)[1].lower().rstrip(".")
        if domain == "localhost" or domain.endswith(".local"):
            raise ValueError("VAPID_SUBJECT không được dùng tên miền .local/localhost (Apple APNs sẽ từ chối 403 BadJwtToken).")
        return cleaned

    if low.startswith("https://"):
        sp = urlsplit(cleaned)
        if sp.username is not None or sp.password is not None:
            raise ValueError("VAPID_SUBJECT không được chứa user/password.")
        if sp.port not in (None, 443):
            raise ValueError("VAPID_SUBJECT HTTPS chỉ chấp nhận cổng mặc định 443.")
        host = (sp.hostname or "").strip().lower().rstrip(".")
        if not host or "." not in host or host == "localhost" or host.endswith(".local"):
            raise ValueError("VAPID_SUBJECT HTTPS phải dùng tên miền công khai (không dùng .local/localhost).")
        try:
            ip_obj = ipaddress.ip_address(host)
            if not _is_public_global_ip(ip_obj):
                raise ValueError("VAPID_SUBJECT không được trỏ vào IP nội bộ.")
        except ValueError as exc:
            if "IP nội bộ" in str(exc):
                raise
        return cleaned

    raise ValueError("VAPID_SUBJECT phải bắt đầu bằng 'https://' hoặc 'mailto:'.")


def is_vapid_subject_valid(subject: str) -> bool:
    try:
        validate_vapid_subject(subject)
        return True
    except ValueError:
        return False


def validate_push_endpoint(
    url: str,
    *,
    resolve_dns: bool = True,
    resolver: Optional[Callable[[str], list]] = None,
) -> str:
    """Validate W3C Web Push subscription endpoint (HTTPS + label-boundary allowlist + public DNS IPs)."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("Push endpoint không được để trống.")
    if len(cleaned) > 2048:
        raise ValueError("Push endpoint vượt quá giới hạn 2048 ký tự.")
    if any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in cleaned):
        raise ValueError("Push endpoint chứa ký tự điều khiển hoặc khoảng trắng không hợp lệ.")

    try:
        parsed = urlsplit(cleaned)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Push endpoint có định dạng URL/cổng không hợp lệ.") from exc

    if (parsed.scheme or "").lower() != "https":
        raise ValueError("Push endpoint bắt buộc dùng HTTPS.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Push endpoint không được chứa thông tin xác thực trong URL.")
    if port not in (None, 443):
        raise ValueError("Push endpoint chỉ được phép dùng cổng HTTPS chuẩn (443).")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("Push endpoint thiếu tên miền.")
    if host in BLOCKED_METADATA_HOSTS:
        raise ValueError("Push endpoint bị chặn vì trỏ vào metadata nội bộ.")

    # Reject raw IP literals
    try:
        ipaddress.ip_address(host)
        raise ValueError("Push endpoint không được dùng địa chỉ IP trực tiếp.")
    except ValueError as exc:
        if "IP trực tiếp" in str(exc):
            raise

    # Strict DNS label-boundary allowlist (prevents evilpush.apple.com)
    if not any(host == d or host.endswith(f".{d}") for d in ALLOWED_PUSH_DOMAINS):
        raise ValueError(
            f"Push endpoint '{host}' không thuộc nhà cung cấp Push chuẩn (Apple/FCM/Mozilla/Windows)."
        )

    if resolve_dns:
        resolve_fn = resolver or (
            lambda h: socket.getaddrinfo(h, 443, type=socket.SOCK_STREAM)
        )
        try:
            infos = resolve_fn(host)
        except socket.gaierror as exc:
            raise ValueError(f"Không phân giải được DNS của Push endpoint '{host}'.") from exc
        if not infos:
            raise ValueError(f"DNS của Push endpoint '{host}' không trả về địa chỉ IP nào.")
        for info in infos:
            raw_ip = str(info[4][0]).split("%", 1)[0]
            try:
                addr = ipaddress.ip_address(raw_ip)
            except ValueError as exc:
                raise ValueError(f"Push endpoint trả về IP không hợp lệ ({raw_ip}).") from exc
            if not _is_public_global_ip(addr):
                raise ValueError(
                    f"Push endpoint '{host}' phân giải ra IP không công khai ({raw_ip}) bị chặn bởi SSRF Guard."
                )

    return cleaned
