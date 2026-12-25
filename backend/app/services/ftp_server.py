"""Embedded FTP / FTPS server (pyftpdlib) hardened for multi-brand IP cameras."""

import hmac
import ipaddress
import logging
import re
import socket
import threading
from pathlib import Path
from typing import Optional

from pyftpdlib.authorizers import AuthenticationFailed, DummyAuthorizer
from pyftpdlib.handlers import FTPHandler
from pyftpdlib.servers import FTPServer

from app.config import get_settings
from app.database import db_session
from app.models import Camera
from app.services.auth_service import (
    check_persistent_lockout,
    notify_security_event,
    record_persistent_failure,
    reset_persistent_lockout,
)
from app.services.cache_service import get_hot_cache
from app.services.crypto_service import decrypt_secret
from app.services.ingestion_service import (
    ALLOWED_EXTENSIONS,
    process_snapshot_file,
    record_camera_connection_event,
)

logger = logging.getLogger(__name__)

_TEMP_EXTENSIONS = {".tmp", ".part", ".uploading", ".temp"}
_FTP_TEST_EXTENSIONS = {".txt"}
_IGNORED_MEDIA_EXTENSIONS = {".dav", ".mp4", ".avi", ".idx", ".mkv", ".h264", ".264"}


def _sanitize_ftp_filename_for_log(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._\[\]@ -]+", "_", (name or "").replace("\x00", ""))
    return cleaned[:160] or "unknown_file"


def _resolve_masquerade_ipv4(host: str) -> Optional[str]:
    clean = (host or "").strip()
    if not clean or clean.lower() in {"localhost", "127.0.0.1", "0.0.0.0", "::1"}:
        return None
    try:
        ipaddress.IPv4Address(clean)
        return clean
    except ValueError:
        try:
            return socket.gethostbyname(clean)
        except OSError:
            return clean


class SQLiteCameraAuthorizer(DummyAuthorizer):
    """Dynamically authenticates FTP users against cameras + per-(IP, username) lockout."""

    def __init__(self, ftp_root: Path) -> None:
        super().__init__()
        self.ftp_root = ftp_root

    def _find_camera(self, username: str) -> Optional[Camera]:
        with db_session() as db:
            cam = db.query(Camera).filter(Camera.ftp_username == username).first()
            if cam is None:
                return None
            db.expunge(cam)
            return cam

    def validate_authentication(self, username: str, password: str, handler) -> None:
        ip = getattr(handler, "remote_ip", "unknown")
        with db_session() as db:
            wait_sec = check_persistent_lockout(db, ip, scope="ftp", username=username)
            if wait_sec > 0:
                raise AuthenticationFailed("Too many failed attempts. Temporarily blocked.")

            cam = db.query(Camera).filter(Camera.ftp_username == username).first()
            expected_pw = decrypt_secret(cam.ftp_password) if cam else ""
            if cam is None or not expected_pw or not hmac.compare_digest(password, expected_pw):
                fails, lock_mins = record_persistent_failure(
                    db, ip, scope="ftp", username=username
                )
                if cam is not None and get_hot_cache().should_record_auth_failure(
                    f"ftp:{cam.id}:{ip}", min_interval_s=5.0
                ):
                    record_camera_connection_event(
                        db,
                        cam.id,
                        status="auth_failed",
                        detail=f"Sai mật khẩu FTP từ IP {ip}",
                        source="ftp",
                        increment_field="rejected_bad_token_count",
                    )
                if lock_mins > 0:
                    notify_security_event(
                        "Khóa tài khoản/IP nghi ngờ Brute-Force FTP",
                        f"IP: {ip} | User thử: {username} | Sai {fails} lần -> khóa {lock_mins} phút.",
                    )
                raise AuthenticationFailed("Invalid FTP username or password.")

            reset_persistent_lockout(db, ip, scope="ftp", username=username)

    def has_user(self, username: str) -> bool:
        return self._find_camera(username) is not None

    def get_home_dir(self, username: str) -> str:
        cam = self._find_camera(username)
        folder_name = cam.id if cam else username
        home = (self.ftp_root / folder_name).resolve()
        home.mkdir(parents=True, exist_ok=True)
        return str(home)

    def get_msg_login(self, username: str) -> str:
        return f"Welcome to HomeGuard AI FTP ({username})."

    def get_msg_quit(self, username: str) -> str:
        return "Goodbye."

    def get_perms(self, username: str) -> str:
        return "elradfmw"

    def has_perm(self, username: str, perm: str, path: str | None = None) -> bool:
        return perm in self.get_perms(username)


def _handle_received_ftp_file(username: str, file: str) -> None:
    file_path = Path(file)
    ext = file_path.suffix.lower()
    display_name = _sanitize_ftp_filename_for_log(file_path.name)

    # Wait for atomic camera renames (.tmp/.part/.uploading -> .jpg)
    if ext in _TEMP_EXTENSIONS:
        logger.debug("Ignoring temporary in-flight FTP file '%s' for user '%s'", display_name, username)
        return

    with db_session() as db:
        cam = db.query(Camera).filter(Camera.ftp_username == username).first()
        camera_id = cam.id if cam is not None else file_path.parent.name

        try:
            file_size = file_path.stat().st_size if file_path.exists() else 0
        except OSError:
            file_size = 0

        if ext in _FTP_TEST_EXTENSIONS:
            file_path.unlink(missing_ok=True)
            if cam is not None:
                record_camera_connection_event(
                    db,
                    cam.id,
                    status="ftp_test_ok",
                    detail=f"Kết nối FTP thành công (nhận file test {display_name})",
                    file_name=display_name,
                    source="ftp",
                )
            logger.info("FTP test file '%s' acknowledged for camera '%s'", display_name, camera_id)
            return

        if file_size == 0 or ext not in ALLOWED_EXTENSIONS:
            file_path.unlink(missing_ok=True)
            reason = (
                f"Bỏ qua file rỗng 0 byte ({display_name})"
                if file_size == 0
                else (
                    f"Bỏ qua video/index ({display_name})"
                    if ext in _IGNORED_MEDIA_EXTENSIONS
                    else f"Bỏ qua file không phải ảnh ({display_name})"
                )
            )
            if cam is not None:
                record_camera_connection_event(
                    db,
                    cam.id,
                    status="non_image_ignored",
                    detail=reason,
                    file_name=display_name,
                    source="ftp",
                    increment_field="ignored_non_image_count",
                )
            logger.info("FTP non-image/empty file handled cleanly for '%s': %s", camera_id, reason)
            return

    try:
        process_snapshot_file(
            camera_id=camera_id,
            ftp_file_path=file_path,
            source="ftp",
        )
    except Exception as exc:
        logger.error(
            "Failed to process FTP snapshot '%s' for camera '%s': %s",
            display_name,
            camera_id,
            exc,
        )


def _check_ssh_sftp_attempt(raw_cmd: str, remote_ip: str, port: int) -> None:
    upper = (raw_cmd or "").upper()
    if upper.startswith("SSH-") or "\x00" in (raw_cmd or ""):
        logger.warning(
            "Phát hiện kết nối SSH/SFTP từ %s vào cổng FTP %d — HomeGuard AI chỉ hỗ trợ FTP/FTPS (cổng %d), KHÔNG hỗ trợ SFTP (cổng 22).",
            remote_ip,
            port,
            port,
        )


class HomeGuardFTPHandler(FTPHandler):
    def on_file_received(self, file: str) -> None:
        _handle_received_ftp_file(self.username, file)

    def on_rename(self, fromname: str, toname: str) -> None:
        if Path(toname).suffix.lower() in ALLOWED_EXTENSIONS:
            _handle_received_ftp_file(self.username, toname)

    def pre_process_command(self, line: str, cmd: str, arg: str) -> None:
        _check_ssh_sftp_attempt(line, getattr(self, "remote_ip", "unknown"), get_settings().ftp_port)
        super().pre_process_command(line, cmd, arg)

    def handle_error(self) -> None:
        logger.warning(
            "FTP protocol/socket error from %s (kiểm tra cấu hình FTP Passive Mode hoặc tắt SFTP).",
            getattr(self, "remote_ip", "unknown"),
        )
        self.close()


class FTPServerManager:
    """Runs pyftpdlib (plain FTP or Explicit FTPS TLS) in a background thread."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._server: Optional[FTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if not self._settings.ftp_enabled:
            logger.info("FTP server is disabled via configuration.")
            return

        authorizer = SQLiteCameraAuthorizer(self._settings.ftp_root_dir)
        handler_cls = HomeGuardFTPHandler

        if self._settings.ftps_configured:
            try:
                from pyftpdlib.handlers import TLS_FTPHandler

                class HomeGuardTLSFTPHandler(TLS_FTPHandler):
                    def on_file_received(self, file: str) -> None:
                        _handle_received_ftp_file(self.username, file)

                    def on_rename(self, fromname: str, toname: str) -> None:
                        if Path(toname).suffix.lower() in ALLOWED_EXTENSIONS:
                            _handle_received_ftp_file(self.username, toname)

                    def pre_process_command(self, line: str, cmd: str, arg: str) -> None:
                        _check_ssh_sftp_attempt(
                            line,
                            getattr(self, "remote_ip", "unknown"),
                            get_settings().ftp_port,
                        )
                        super().pre_process_command(line, cmd, arg)

                HomeGuardTLSFTPHandler.certfile = self._settings.ftp_tls_cert
                HomeGuardTLSFTPHandler.keyfile = self._settings.ftp_tls_key
                HomeGuardTLSFTPHandler.tls_control_required = True
                HomeGuardTLSFTPHandler.tls_data_required = True
                handler_cls = HomeGuardTLSFTPHandler
                logger.info("FTPS (Explicit TLS) enabled with cert=%s", self._settings.ftp_tls_cert)
            except Exception as exc:
                logger.warning(
                    "FTPS requested but TLS_FTPHandler unavailable (%s); falling back to plain FTP.",
                    exc,
                )

        handler_cls.authorizer = authorizer
        handler_cls.timeout = 60
        handler_cls.passive_ports = range(
            self._settings.ftp_passive_ports_start,
            self._settings.ftp_passive_ports_end + 1,
        )
        handler_cls.banner = "HomeGuard AI FTP Ready"

        masq_ip = _resolve_masquerade_ipv4(self._settings.ftp_public_host)
        if masq_ip:
            handler_cls.masquerade_address = masq_ip
            logger.info("FTP Passive Mode masquerade_address=%s", masq_ip)
        else:
            logger.warning(
                "FTP_PUBLIC_HOST đang là '%s' — camera thật trong LAN/WAN có thể lỗi FTP Passive Mode (PASV). Hãy đặt IP LAN/VPS thật trong .env.",
                self._settings.ftp_public_host,
            )

        try:
            address = (self._settings.ftp_host, self._settings.ftp_port)
            self._server = FTPServer(address, handler_cls)
            self._thread = threading.Thread(
                target=self._server.serve_forever,
                kwargs={"timeout": 1.0, "blocking": True},
                name="homeguard-ftp",
                daemon=True,
            )
            self._thread.start()
            logger.info(
                "FTP server listening on %s:%d (FTPS=%s, passive=%d-%d)",
                self._settings.ftp_host,
                self._settings.ftp_port,
                self._settings.ftps_configured,
                self._settings.ftp_passive_ports_start,
                self._settings.ftp_passive_ports_end,
            )
        except Exception as exc:
            logger.error("Failed to start FTP server on port %d: %s", self._settings.ftp_port, exc)
            self._server = None
            self._thread = None

    def stop(self) -> None:
        if self._server is not None:
            try:
                self._server.close_all()
                logger.info("FTP server stopped.")
            except Exception as exc:
                logger.warning("Error stopping FTP server: %s", exc)
            finally:
                self._server = None
                self._thread = None
