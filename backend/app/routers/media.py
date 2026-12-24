"""Phase 5 Security: Signed Expiring Media URLs + Authenticated canonical path media serving."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse

from app.config import get_settings
from app.models import User
from app.services.auth_service import get_optional_user, verify_media_signature

router = APIRouter(tags=["media"])


def _serve_protected_file(
    subpath: str,
    user: Optional[User],
    exp: Optional[int],
    sig: Optional[str],
) -> FileResponse:
    has_valid_sig = verify_media_signature(subpath, exp, sig)
    if not has_valid_sig and user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Yêu cầu đăng nhập hoặc URL ảnh đã hết hạn chữ ký.",
        )

    settings = get_settings()
    base_dir = settings.storage_dir.resolve()
    if "\x00" in subpath:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Đường dẫn không hợp lệ.")

    target = (base_dir / subpath).resolve()
    if not target.is_relative_to(base_dir) or not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tệp.")

    return FileResponse(
        target,
        headers={
            "Cache-Control": "private, no-store, max-age=0",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/storage/{subpath:path}", include_in_schema=False)
def get_storage_file(
    subpath: str,
    exp: Optional[int] = Query(default=None),
    sig: Optional[str] = Query(default=None),
    user: Optional[User] = Depends(get_optional_user),
):
    return _serve_protected_file(subpath, user, exp, sig)


@router.get("/api/media/{subpath:path}")
def get_api_media_file(
    subpath: str,
    exp: Optional[int] = Query(default=None),
    sig: Optional[str] = Query(default=None),
    user: Optional[User] = Depends(get_optional_user),
):
    return _serve_protected_file(subpath, user, exp, sig)
