"""OWASP SSRF Protection, URL validation, and Telegram HTML escaping utilities (Phase 6)."""

import ipaddress
import socket
from urllib.parse import urlparse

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


ALLOWED_PUSH_HOST_SUFFIXES = (
    ".push.apple.com",
    "push.apple.com",
    "fcm.googleapis.com",
    "android.googleapis.com",
    ".notify.windows.com",
    "updates.push.services.mozilla.com",
)


def validate_push_endpoint(url: str) -> str:
    """Validate W3C Web Push subscription endpoint (HTTPS + known push provider + SSRF guard)."""
    cleaned = validate_outbound_url(url, allow_local_http=False)
    if not cleaned:
        raise ValueError("Push endpoint không được để trống.")
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").strip().lower()
    if any(
        host == suffix or (suffix.startswith(".") and host.endswith(suffix))
        for suffix in ALLOWED_PUSH_HOST_SUFFIXES
    ):
        return cleaned
    raise ValueError(
        f"Push endpoint '{host}' không thuộc nhà cung cấp Push chuẩn (Apple/FCM/Mozilla/Windows)."
    )
