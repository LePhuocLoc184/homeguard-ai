"""Phase 4 Security: Authenticated media serving for snapshots and face thumbnails."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse

from app.config import get_settings
from app.models import User
from app.services.auth_service import require_auth

router = APIRouter(tags=["media"])


def _serve_protected_file(subpath: str) -> FileResponse:
    settings = get_settings()
    base_dir = settings.storage_dir.resolve()
    target = (base_dir / subpath).resolve()

    if not target.is_relative_to(base_dir) or not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tệp.")

    return FileResponse(target, headers={"Cache-Control": "private, max-age=3600"})


@router.get("/storage/{subpath:path}", include_in_schema=False)
def get_storage_file(subpath: str, _user: User = Depends(require_auth)):
    """Serve /storage/* only to authenticated dashboard sessions."""
    return _serve_protected_file(subpath)


@router.get("/api/media/{subpath:path}")
def get_api_media_file(subpath: str, _user: User = Depends(require_auth)):
    """Authenticated media endpoint alias."""
    return _serve_protected_file(subpath)
