"""Generate strong secrets and passwords for HomeGuard AI (.env ready, NEVER overwrites .env)."""

import secrets
import sys

try:
    from cryptography.fernet import Fernet
except ImportError:
    Fernet = None


def main() -> int:
    auth_secret = secrets.token_urlsafe(48)
    fernet_key = (
        Fernet.generate_key().decode("ascii")
        if Fernet is not None
        else "<cai cryptography de sinh Fernet key>"
    )
    pg_super = secrets.token_urlsafe(24)
    pg_migrator = secrets.token_urlsafe(24)
    pg_app = secrets.token_urlsafe(24)

    print("# === DAN VAO FILE .env CUA BAN (KHONG CHIA SE) ===")
    print(f"AUTH_SECRET_KEY={auth_secret}")
    print(f"SECRETS_ENCRYPTION_KEY={fernet_key}")
    print("")
    print("# PostgreSQL Dual-Role Passwords (Docker / VPS)")
    print(f"POSTGRES_PASSWORD={pg_super}")
    print(f"POSTGRES_MIGRATOR_USER=homeguard_migrator")
    print(f"POSTGRES_MIGRATOR_PASSWORD={pg_migrator}")
    print(f"POSTGRES_APP_USER=homeguard_app")
    print(f"POSTGRES_APP_PASSWORD={pg_app}")
    print("")
    print("# Connection Strings (Docker internal network 'postgres:5432')")
    print(
        f"DATABASE_URL=postgresql+psycopg://homeguard_app:{pg_app}@postgres:5432/homeguard"
    )
    print(
        f"MIGRATION_DATABASE_URL=postgresql+psycopg://homeguard_migrator:{pg_migrator}@postgres:5432/homeguard"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
