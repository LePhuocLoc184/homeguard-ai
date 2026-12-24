"""PostgreSQL custom-format backup (`pg_dump -Fc`), optional scrypt+Fernet encryption, retention & verify.

Usage:
  $env:PYTHONPATH = "backend"
  python backend/scripts/backup_pg.py --passphrase "MySecretPass" --keep 7
  python backend/scripts/backup_pg.py --verify data/pg_backups/homeguard_20261224.dump.hgbackup --passphrase "MySecretPass"
"""

import argparse
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from app.config import get_settings
from app.services.crypto_service import BACKUP_MAGIC, decrypt_backup_bytes, encrypt_backup_bytes


def _run_pg_cmd(cmd: list[str], env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)


def _pg_env_and_conn_args(pg_url: str) -> tuple[dict[str, str], list[str]]:
    clean_url = pg_url.replace("postgresql+psycopg://", "postgresql://")
    parsed = urlparse(clean_url)
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = parsed.password
    args = [
        "-h",
        parsed.hostname or "localhost",
        "-p",
        str(parsed.port or 5432),
        "-U",
        parsed.username or "homeguard_migrator",
    ]
    return env, args, (parsed.path.lstrip("/") or "homeguard")


def verify_dump_file(target: Path, passphrase: str = "") -> bool:
    if not target.is_file():
        print(f"[FAIL] File not found: {target}")
        return False

    blob = target.read_bytes()
    is_enc = blob.startswith(BACKUP_MAGIC)
    tmp_path: Path | None = None
    dump_path = target

    try:
        if is_enc:
            if not passphrase:
                print("[FAIL] Encrypted .hgbackup requires --passphrase")
                return False
            raw_dump = decrypt_backup_bytes(blob, passphrase)
            with tempfile.NamedTemporaryFile(suffix=".dump", delete=False) as tf:
                tmp_path = Path(tf.name)
                tf.write(raw_dump)
            dump_path = tmp_path

        proc = subprocess.run(
            ["pg_restore", "--list", str(dump_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            print(f"[FAIL] pg_restore --list error: {proc.stderr.strip()}")
            return False

        table_lines = [line for line in proc.stdout.splitlines() if " TABLE " in line]
        print(
            f"[PASS] Verified PostgreSQL archive ({'encrypted' if is_enc else 'plain'}), "
            f"tables={len(table_lines)}"
        )
        return True
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def create_backup(pg_url: str, out_dir: Path, passphrase: str = "", keep: int = 7) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    env, args, db_name = _pg_env_and_conn_args(pg_url)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    raw_dump = out_dir / f"homeguard_{stamp}.dump"

    cmd = ["pg_dump", *args, "-Fc", "-f", str(raw_dump), db_name]
    proc = _run_pg_cmd(cmd, env)
    if proc.returncode != 0:
        print(f"[FAIL] pg_dump failed: {proc.stderr.strip()}")
        raw_dump.unlink(missing_ok=True)
        return 1

    final_path = raw_dump
    if passphrase:
        enc_bytes = encrypt_backup_bytes(raw_dump.read_bytes(), passphrase)
        raw_dump.unlink(missing_ok=True)
        final_path = out_dir / f"homeguard_{stamp}.dump.hgbackup"
        final_path.write_bytes(enc_bytes)

    # Verify newly written archive
    ok = verify_dump_file(final_path, passphrase=passphrase)

    # Retention cleanup: keep newest N backups
    archives = sorted(
        [*out_dir.glob("homeguard_*.dump"), *out_dir.glob("homeguard_*.dump.hgbackup")],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for stale in archives[max(1, keep) :]:
        stale.unlink(missing_ok=True)

    print(f"[OK] Saved backup: {final_path} ({final_path.stat().st_size // 1024} KB)")
    return 0 if ok else 1


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="HomeGuard AI PostgreSQL Backup & Verify")
    parser.add_argument("--pg-url", default=settings.effective_migration_url)
    parser.add_argument("--out-dir", type=Path, default=settings.pg_backup_dir)
    parser.add_argument("--passphrase", default="")
    parser.add_argument("--keep", type=int, default=settings.pg_backup_keep_count)
    parser.add_argument("--verify", type=Path, default=None)
    args = parser.parse_args()

    if args.verify is not None:
        return 0 if verify_dump_file(args.verify, passphrase=args.passphrase) else 1

    if not args.pg_url.startswith("postgresql"):
        print("[ERROR] DATABASE_URL / --pg-url is not PostgreSQL. Use Web UI Admin Backup for SQLite.")
        return 1

    return create_backup(args.pg_url, args.out_dir, passphrase=args.passphrase, keep=args.keep)


if __name__ == "__main__":
    sys.exit(main())
