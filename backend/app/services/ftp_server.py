"""Embedded FTP / FTPS server (pyftpdlib) with Fernet-decrypted credentials & persistent lockout."""

import hmac
import logging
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
from app.services.crypto_service import decrypt_secret
from app.services.ingestion_service import ALLOWED_EXTENSIONS, process_snapshot_file

logger = logging.getLogger(__name__)


class SQLiteCameraAuthorizer(DummyAuthorizer):
    """Dynamically authenticates FTP users against SQLite cameras + persistent lockout."""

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
            wait_sec = check_persistent_lockout(db, ip, scope="ftp")
            if wait_sec > 0:
                raise AuthenticationFailed("Too many failed attempts. Temporarily blocked.")

            cam = db.query(Camera).filter(Camera.ftp_username == username).first()
            expected_pw = decrypt_secret(cam.ftp_password) if cam else ""
            if cam is None or not expected_pw or not hmac.compare_digest(password, expected_pw):
                fails, lock_mins = record_persistent_failure(db, ip, scope="ftp")
                if lock_mins > 0:
                    notify_security_event(
                        "Khóa IP nghi ngờ Brute-Force FTP",
                        f"IP: {ip} | User thử: {username} | Sai {fails} lần -> khóa {lock_mins} phút.",
                    )
                raise AuthenticationFailed("Invalid FTP username or password.")

            reset_persistent_lockout(db, ip, scope="ftp")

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
    if file_path.suffix.lower() not in ALLOWED_EXTENSIONS:
        file_path.unlink(missing_ok=True)
        return

    camera_id = file_path.parent.name
    with db_session() as db:
        cam = db.query(Camera).filter(Camera.ftp_username == username).first()
        if cam is not None:
            camera_id = cam.id

    try:
        process_snapshot_file(
            camera_id=camera_id,
            ftp_file_path=file_path,
            source="ftp",
        )
    except Exception as exc:
        logger.error(
            "Failed to process FTP snapshot '%s' for camera '%s': %s",
            file_path,
            camera_id,
            exc,
        )


class HomeGuardFTPHandler(FTPHandler):
    def on_file_received(self, file: str) -> None:
        _handle_received_ftp_file(self.username, file)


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
        handler_cls.passive_ports = range(
            self._settings.ftp_passive_ports_start,
            self._settings.ftp_passive_ports_end + 1,
        )
        handler_cls.banner = "HomeGuard AI FTP Ready"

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
                "FTP server listening on %s:%d (FTPS=%s)",
                self._settings.ftp_host,
                self._settings.ftp_port,
                self._settings.ftps_configured,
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
