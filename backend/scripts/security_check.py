"""HomeGuard AI Production Security Self-Audit CLI (`PASS / WARN / FAIL`).

Usage:
  $env:PYTHONPATH = "backend"
  python backend/scripts/security_check.py
"""

import sys
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import text

from app.config import PROJECT_ROOT, get_settings
from app.database import engine, db_session
from app.services.auth_service import verify_audit_chain
from app.services.crypto_service import is_encryption_ready


def main() -> int:
    settings = get_settings()
    counts = {"PASS": 0, "WARN": 0, "FAIL": 0}

    def report(level: str, check_name: str, detail: str) -> None:
        counts[level] += 1
        print(f"[{level:<4}] {check_name}: {detail}")

    # 1. .env in .gitignore
    gi_path = PROJECT_ROOT / ".gitignore"
    gi_text = gi_path.read_text(encoding="utf-8") if gi_path.exists() else ""
    if ".env" in gi_text.splitlines():
        report("PASS", ".gitignore", ".env được loại khỏi Git")
    else:
        report("FAIL", ".gitignore", ".env chưa nằm trong .gitignore!")

    # 2. APP_ENV & COOKIE_SECURE & CORS
    if settings.is_production:
        report("PASS", "APP_ENV", "production (/docs và /openapi.json đã ẩn)")
        if settings.cookie_secure:
            report("PASS", "COOKIE_SECURE", "true (HTTPS cookie)")
        else:
            report("FAIL", "COOKIE_SECURE", "APP_ENV=production nhưng COOKIE_SECURE=false!")
    else:
        report("WARN", "APP_ENV", f"đang chạy '{settings.app_env}' (đổi sang production khi lên VPS)")

    if "*" in settings.allowed_origin_list:
        report("FAIL", "ALLOWED_ORIGINS", "Chứa wildcard '*' gây rủi ro CORS!")
    else:
        report("PASS", "ALLOWED_ORIGINS", ", ".join(settings.allowed_origin_list))

    # 3. AUTH_SECRET_KEY & SECRETS_ENCRYPTION_KEY
    raw_secret = settings.auth_secret_key.strip()
    if len(raw_secret) >= 32:
        report("PASS", "AUTH_SECRET_KEY", f"độ dài {len(raw_secret)} ký tự")
    elif raw_secret:
        report("FAIL", "AUTH_SECRET_KEY", "quá ngắn (< 32 ký tự)")
    else:
        report("WARN", "AUTH_SECRET_KEY", "đang dùng khóa tự sinh trong data/.auth_secret; nên đặt cố định trong .env")

    if is_encryption_ready():
        report("PASS", "SECRETS_ENCRYPTION_KEY", "Fernet sẵn sàng mã hóa secrets trong DB")
    else:
        report("WARN", "SECRETS_ENCRYPTION_KEY", "chưa cấu hình -> secrets DB lưu plaintext fallback")

    # 4. Camera token & FTP transport
    if settings.require_camera_token:
        report("PASS", "REQUIRE_CAMERA_TOKEN", "true")
    else:
        report("WARN", "REQUIRE_CAMERA_TOKEN", "false (nên bật true khi đưa lên Cloud VPS)")

    if settings.ftp_enabled:
        if settings.ftps_configured:
            report("PASS", "FTPS", "Explicit TLS đã bật")
        elif settings.ftp_public_host not in {"localhost", "127.0.0.1"}:
            report(
                "WARN",
                "FTP Public Host",
                f"FTP không mã hóa đang gán FTP_PUBLIC_HOST={settings.ftp_public_host} — nên dùng Tailscale/WireGuard VPN hoặc bật FTPS",
            )
        else:
            report("PASS", "FTP Local", "chạy nội bộ localhost")

    # 5. Database backend & Least-Privilege PostgreSQL checks
    if settings.is_postgres:
        parsed = urlparse(settings.effective_database_url.replace("postgresql+psycopg://", "postgresql://"))
        db_user = parsed.username or ""
        if db_user in {"postgres", "homeguard_migrator"}:
            report("FAIL", "PG Runtime Role", f"Đang chạy backend bằng '{db_user}' — phải dùng role tối thiểu 'homeguard_app'!")
        else:
            report("PASS", "PG Runtime Role", f"đang dùng role '{db_user}'")

        try:
            with engine.connect() as conn:
                is_super = conn.execute(
                    text("SELECT usesuper FROM pg_user WHERE usename = current_user")
                ).scalar()
                if is_super:
                    report("FAIL", "PG Superuser", "Runtime role hiện tại là SUPERUSER!")
                else:
                    report("PASS", "PG Superuser", "không phải superuser")

                # Verify append-only on audit_logs
                can_update = conn.execute(
                    text("SELECT has_table_privilege(current_user, 'audit_logs', 'UPDATE')")
                ).scalar()
                can_delete = conn.execute(
                    text("SELECT has_table_privilege(current_user, 'audit_logs', 'DELETE')")
                ).scalar()
                if can_update or can_delete:
                    report("FAIL", "audit_logs Append-Only", f"role '{db_user}' vẫn có quyền UPDATE/DELETE trên audit_logs!")
                else:
                    report("PASS", "audit_logs Append-Only", "chỉ cho phép SELECT & INSERT")
        except Exception as exc:
            report("FAIL", "PG Connection", str(exc))
    else:
        report("WARN", "Database", "Đang chạy SQLite (khuyên chuyển sang PostgreSQL dual-role khi lên Cloud VPS)")

    # 6. Audit Chain verification
    try:
        with db_session() as db:
            res = verify_audit_chain(db)
            if res["valid"]:
                report("PASS", "Audit Hash Chain", f"toàn vẹn {res['checked_count']}/{res['total_count']} bản ghi")
            else:
                report("FAIL", "Audit Hash Chain", f"bị phá vỡ tại bản ghi #{res['broken_at_id']}")
    except Exception as exc:
        report("WARN", "Audit Hash Chain", f"chưa kiểm tra được: {exc}")

    print(f"\nTong ket: PASS={counts['PASS']} | WARN={counts['WARN']} | FAIL={counts['FAIL']}")
    return 1 if counts["FAIL"] > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
