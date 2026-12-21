"""Embedded FTP server (pyftpdlib) backed by SQLite camera credentials."""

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
from app.services.ingestion_service import ALLOWED_EXTENSIONS, process_snapshot_file

logger = logging.getLogger(__name__)


class SQLiteCameraAuthorizer(DummyAuthorizer):
    """Dynamically authenticates FTP users against the SQLite cameras table."""

    def __init__(self, ftp_root: Path) -> None:
        super().__init__()
        self.ftp_root = ftp_root

    def _find_camera(self, username: str) -> Optional[Camera]:
        with db_session() as db:
            cam = db.query(Camera).filter(Camera.ftp_username == username).first()
            if cam is None:
                return None
            # Detach needed attributes before session closes
            db.expunge(cam)
            return cam

    def validate_authentication(self, username: str, password: str, handler) -> None:
        cam = self._find_camera(username)
        if cam is None or cam.ftp_password != password:
            raise AuthenticationFailed("Invalid FTP username or password.")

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
        # e=change dir, l=list, r=retrieve, w=write, m=mkdir, d=delete, f=rename
        return "elradfmw"

    def has_perm(self, username: str, perm: str, path: str | None = None) -> bool:
        return perm in self.get_perms(username)


class HomeGuardFTPHandler(FTPHandler):
    """Triggers the AI ingestion pipeline whenever a camera finishes uploading an image."""

    def on_file_received(self, file: str) -> None:
        file_path = Path(file)
        if file_path.suffix.lower() not in ALLOWED_EXTENSIONS:
            logger.debug("Ignoring non-image FTP upload: %s", file_path)
            return

        camera_id = file_path.parent.name
        with db_session() as db:
            cam = db.query(Camera).filter(Camera.ftp_username == self.username).first()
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


class FTPServerManager:
    """Runs pyftpdlib in a background thread alongside FastAPI."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._server: Optional[FTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        """Start the FTP server in a daemon thread if enabled."""
        if not self._settings.ftp_enabled:
            logger.info("FTP server is disabled via configuration.")
            return

        authorizer = SQLiteCameraAuthorizer(self._settings.ftp_root_dir)
        handler = HomeGuardFTPHandler
        handler.authorizer = authorizer
        handler.passive_ports = range(
            self._settings.ftp_passive_ports_start,
            self._settings.ftp_passive_ports_end + 1,
        )
        handler.banner = "HomeGuard AI FTP Ready"

        try:
            address = (self._settings.ftp_host, self._settings.ftp_port)
            self._server = FTPServer(address, handler)
            self._thread = threading.Thread(
                target=self._server.serve_forever,
                kwargs={"timeout": 1.0, "blocking": True},
                name="homeguard-ftp",
                daemon=True,
            )
            self._thread.start()
            logger.info(
                "FTP server listening on %s:%d (root=%s)",
                self._settings.ftp_host,
                self._settings.ftp_port,
                self._settings.ftp_root_dir,
            )
        except Exception as exc:
            logger.error("Failed to start FTP server on port %d: %s", self._settings.ftp_port, exc)
            self._server = None
            self._thread = None

    def stop(self) -> None:
        """Stop the FTP server cleanly."""
        if self._server is not None:
            try:
                self._server.close_all()
                logger.info("FTP server stopped.")
            except Exception as exc:
                logger.warning("Error stopping FTP server: %s", exc)
            finally:
                self._server = None
                self._thread = None
