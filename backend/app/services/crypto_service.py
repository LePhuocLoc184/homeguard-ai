"""Phase 5 Security: Fernet DB secret encryption & passphrase-encrypted .hgbackup archives."""

import base64
import hashlib
import logging
import secrets
from typing import Optional

from app.config import get_settings

logger = logging.getLogger(__name__)

ENC_PREFIX = "enc:v1:"
BACKUP_MAGIC = b"HGBKP1"
_WARNED_NO_KEY = False

try:
    from cryptography.fernet import Fernet, InvalidToken

    HAS_CRYPTOGRAPHY = True
except ImportError:  # pragma: no cover
    Fernet = None  # type: ignore
    InvalidToken = Exception  # type: ignore
    HAS_CRYPTOGRAPHY = False


def _get_db_fernet() -> Optional["Fernet"]:
    global _WARNED_NO_KEY
    settings = get_settings()
    raw_key = settings.secrets_encryption_key.strip()
    if not raw_key:
        if not _WARNED_NO_KEY:
            logger.warning(
                "SECRETS_ENCRYPTION_KEY is not set in .env; DB secrets fall back to plaintext storage."
            )
            _WARNED_NO_KEY = True
        return None
    if not HAS_CRYPTOGRAPHY:
        if not _WARNED_NO_KEY:
            logger.warning(
                "cryptography package unavailable; cannot encrypt DB secrets with Fernet."
            )
            _WARNED_NO_KEY = True
        return None

    try:
        return Fernet(raw_key.encode("ascii"))
    except Exception:
        # Derive valid 32-byte urlsafe base64 Fernet key via SHA-256 if custom string given
        derived = base64.urlsafe_b64encode(hashlib.sha256(raw_key.encode("utf-8")).digest())
        return Fernet(derived)


def is_encryption_ready() -> bool:
    return _get_db_fernet() is not None


def encrypt_secret(plaintext: str) -> str:
    """Encrypt secret string with Fernet (`enc:v1:...`), or fallback safely if key not set."""
    if not plaintext:
        return ""
    if plaintext.startswith(ENC_PREFIX):
        return plaintext
    fernet = _get_db_fernet()
    if fernet is None:
        return plaintext
    token = fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")
    return f"{ENC_PREFIX}{token}"


def decrypt_secret(stored: Optional[str]) -> str:
    """Decrypt `enc:v1:...` secret string; transparently return legacy plaintext values."""
    if not stored:
        return ""
    if not stored.startswith(ENC_PREFIX):
        return stored
    fernet = _get_db_fernet()
    if fernet is None:
        logger.error("Encrypted secret encountered in DB, but SECRETS_ENCRYPTION_KEY is missing!")
        return ""
    token = stored[len(ENC_PREFIX) :]
    try:
        return fernet.decrypt(token.encode("ascii")).decode("utf-8")
    except Exception as exc:
        logger.error("Failed to decrypt DB secret (wrong SECRETS_ENCRYPTION_KEY?): %s", exc)
        return ""


def _derive_fernet_from_passphrase(passphrase: str, salt: bytes) -> "Fernet":
    if not HAS_CRYPTOGRAPHY:
        raise RuntimeError("Gói cryptography chưa sẵn sàng để mã hóa/giải mã file backup.")
    dk = hashlib.scrypt(
        passphrase.encode("utf-8"),
        salt=salt,
        n=16384,
        r=8,
        p=1,
        dklen=32,
    )
    return Fernet(base64.urlsafe_b64encode(dk))


def encrypt_backup_bytes(zip_bytes: bytes, passphrase: str) -> bytes:
    """Encrypt a ZIP archive using scrypt + Fernet into a `.hgbackup` blob."""
    if len(passphrase) < 8:
        raise ValueError("Mật khẩu mã hóa backup phải có ít nhất 8 ký tự.")
    salt = secrets.token_bytes(16)
    fernet = _derive_fernet_from_passphrase(passphrase, salt)
    ciphertext = fernet.encrypt(zip_bytes)
    return BACKUP_MAGIC + salt + ciphertext


def decrypt_backup_bytes(blob: bytes, passphrase: str) -> bytes:
    """Verify and decrypt a `.hgbackup` blob back into raw ZIP bytes."""
    if not blob.startswith(BACKUP_MAGIC) or len(blob) < len(BACKUP_MAGIC) + 32:
        raise ValueError("File không đúng định dạng .hgbackup của HomeGuard AI.")
    salt_start = len(BACKUP_MAGIC)
    salt = blob[salt_start : salt_start + 16]
    ciphertext = blob[salt_start + 16 :]
    fernet = _derive_fernet_from_passphrase(passphrase, salt)
    try:
        return fernet.decrypt(ciphertext)
    except InvalidToken as exc:
        raise ValueError("Mật khẩu giải mã không đúng hoặc file backup đã bị sửa đổi.") from exc
