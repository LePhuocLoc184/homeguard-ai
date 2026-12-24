"""Idempotent, zero-data-loss SQLite -> PostgreSQL migration & verification script (Phase 6).

Usage:
  $env:PYTHONPATH = "backend"
  python backend/scripts/migrate_sqlite_to_pg.py --sqlite data/homeguard.db --pg-url postgresql+psycopg://homeguard_migrator:PASS@127.0.0.1:5432/homeguard
"""

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple
from urllib.parse import quote_plus

import numpy as np
from dotenv import dotenv_values
from sqlalchemy import text

from app import models  # noqa: F401
from app.config import PROJECT_ROOT
from app.database import Base, _apply_postgres_migrations, build_engine

TABLES_IN_ORDER: List[Tuple[str, Any]] = [
    ("users", models.User),
    ("system_state", models.SystemState),
    ("cameras", models.Camera),
    ("known_faces", models.KnownFace),
    ("face_embeddings", models.FaceEmbedding),
    ("house_mode_schedules", models.HouseModeSchedule),
    ("events", models.Event),
    ("audit_logs", models.AuditLog),
    ("user_sessions", models.UserSession),
    ("ip_lockouts", models.IpLockout),
    ("api_tokens", models.ApiToken),
]


def _coerce_value(col_name: str, val: Any, col_type_cls: str) -> Any:
    if val is None:
        return None
    if col_type_cls == "Boolean":
        return bool(val)
    return val


def migrate(sqlite_path: Path, pg_url: str, verify_only: bool = False) -> int:
    if not sqlite_path.is_file():
        print(f"[ERROR] SQLite file not found: {sqlite_path}")
        return 1
    if not pg_url.startswith("postgresql"):
        print("[ERROR] --pg-url must be a postgresql+psycopg:// connection string.")
        return 1

    # Open SQLite strictly read-only via URI mode=ro so original file is never modified
    ro_uri = f"file:{sqlite_path.resolve().as_posix()}?mode=ro"
    sq_conn = sqlite3.connect(ro_uri, uri=True)
    sq_conn.row_factory = sqlite3.Row

    pg_engine = build_engine(pg_url)
    Base.metadata.create_all(bind=pg_engine)
    _apply_postgres_migrations(pg_engine)

    if not verify_only:
        with pg_engine.begin() as pg_conn:
            for table_name, model_cls in TABLES_IN_ORDER:
                tbl = model_cls.__table__
                sq_rows_meta = sq_conn.execute(f"PRAGMA table_info({table_name})").fetchall()
                if not sq_rows_meta:
                    continue
                sq_cols = {r[1] for r in sq_rows_meta}
                model_cols = [c for c in tbl.columns if c.name in sq_cols]
                col_names = [c.name for c in model_cols]
                if not col_names:
                    continue

                rows = sq_conn.execute(
                    f"SELECT {', '.join(col_names)} FROM {table_name}"
                ).fetchall()
                if not rows:
                    continue

                pk_cols = [c.name for c in tbl.primary_key.columns]
                placeholders = ", ".join(f":{c}" for c in col_names)
                col_list = ", ".join(col_names)
                conflict = (
                    f"ON CONFLICT ({', '.join(pk_cols)}) DO NOTHING" if pk_cols else ""
                )
                stmt = text(
                    f"INSERT INTO {table_name} ({col_list}) VALUES ({placeholders}) {conflict}"
                )

                for r in rows:
                    params = {}
                    for col in model_cols:
                        raw_v = r[col.name]
                        tname = type(col.type).__name__
                        if tname == "Boolean":
                            params[col.name] = bool(raw_v) if raw_v is not None else None
                        elif tname == "DateTime" and isinstance(raw_v, str) and raw_v.strip():
                            dt = datetime.fromisoformat(raw_v.strip().replace("Z", "+00:00"))
                            params[col.name] = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
                        elif tname == "JsonbText" and isinstance(raw_v, str):
                            try:
                                params[col.name] = json.dumps(json.loads(raw_v))
                            except (ValueError, TypeError):
                                params[col.name] = raw_v
                        else:
                            params[col.name] = raw_v

                    # If using JsonbText / FloatArrayText, bind via ORM-style cast cleanly
                    if any(type(c.type).__name__ in {"JsonbText", "FloatArrayText"} for c in model_cols):
                        # Cast JSONB/ARRAY safely via SQLAlchemy Table insert + ON CONFLICT check
                        pk_filter = {pk: params[pk] for pk in pk_cols}
                        if pk_filter:
                            where = " AND ".join(f"{k} = :{k}" for k in pk_filter)
                            exists = pg_conn.execute(
                                text(f"SELECT 1 FROM {table_name} WHERE {where}"), pk_filter
                            ).fetchone()
                            if exists:
                                continue
                        # Map explicit JSONB/FloatArray values properly
                        orm_row = {}
                        for col in model_cols:
                            val = params[col.name]
                            tname = type(col.type).__name__
                            if tname == "JsonbText" and isinstance(val, str):
                                try:
                                    val = json.loads(val)
                                except (ValueError, TypeError):
                                    pass
                            elif tname == "FloatArrayText" and isinstance(val, str):
                                val = [float(x) for x in json.loads(val)]
                            orm_row[col.name] = val
                        pg_conn.execute(tbl.insert().values(**orm_row))
                    else:
                        pg_conn.execute(stmt, params)

                # Reset PostgreSQL serial/identity sequence cleanly
                for pk in tbl.primary_key.columns:
                    if pk.autoincrement and str(pk.type) in {"INTEGER", "BIGINT", "Integer", "BigInteger"}:
                        pg_conn.execute(
                            text(
                                f"SELECT setval(pg_get_serial_sequence('{table_name}', '{pk.name}'), "
                                f"COALESCE((SELECT MAX({pk.name}) FROM {table_name}), 1), true)"
                            )
                        )

    # Verification: Row count parity + Audit chain check + Face embedding sample check
    print("\n=== DOI CHIEU DU LIEU SQLITE <-> POSTGRESQL ===")
    print(f"{'Bang':<24} | {'SQLite':>8} | {'Postgres':>8} | {'Trang thai'}")
    print("-" * 58)
    mismatch = False
    with pg_engine.connect() as pg_conn:
        for table_name, _ in TABLES_IN_ORDER:
            has_sq = sq_conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
            ).fetchone()
            sq_cnt = sq_conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0] if has_sq else 0
            pg_cnt = pg_conn.execute(text(f"SELECT COUNT(*) FROM {table_name}")).fetchone()[0]
            ok = pg_cnt >= sq_cnt
            if not ok:
                mismatch = True
            print(f"{table_name:<24} | {sq_cnt:>8} | {pg_cnt:>8} | {'OK' if ok else 'THIEU!'}")

        # Compare sample SFace embedding vector fidelity
        sq_emb = sq_conn.execute(
            "SELECT id, embedding_json FROM face_embeddings ORDER BY id ASC LIMIT 1"
        ).fetchone()
        if sq_emb is not None:
            pg_emb = pg_conn.execute(
                text("SELECT id, embedding_json FROM face_embeddings WHERE id = :id"),
                {"id": sq_emb["id"]},
            ).fetchone()
            if pg_emb is not None:
                v_sq = np.array(json.loads(sq_emb["embedding_json"]), dtype=np.float32)
                v_pg = np.array(pg_emb[1], dtype=np.float32)
                max_diff = float(np.max(np.abs(v_sq - v_pg)))
                print(f"\n[Face Embedding Check] id={sq_emb['id']} max_abs_diff={max_diff:.2e} ({'OK' if max_diff < 1e-5 else 'WARN'})")

        # Compare audit_logs head hash
        pg_last = pg_conn.execute(
            text("SELECT id, entry_hash FROM audit_logs ORDER BY id DESC LIMIT 1")
        ).fetchone()
        sq_last = sq_conn.execute(
            "SELECT id, entry_hash FROM audit_logs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if sq_last and pg_last:
            same = sq_last["id"] == pg_last[0] and sq_last["entry_hash"] == pg_last[1]
            print(f"[Audit Chain Head] SQLite=#{sq_last['id']} vs PG=#{pg_last[0]} -> {'MATCH' if same else 'CHECK'}")

    sq_conn.close()
    pg_engine.dispose()
    return 1 if mismatch else 0


def _resolve_pg_url_from_env(host_override: str = "127.0.0.1", port_override: int = 5432) -> str:
    env_path = PROJECT_ROOT / ".env"
    vals: Dict[str, str] = {}
    if env_path.is_file():
        vals = {k: (v or "") for k, v in dotenv_values(env_path).items() if k}

    explicit = vals.get("MIGRATION_DATABASE_URL", "").strip()
    if explicit:
        # When running on Windows host while Compose maps 127.0.0.1:5432, swap internal hostname 'postgres'
        if "@postgres:" in explicit and host_override == "127.0.0.1":
            return explicit.replace("@postgres:", "@127.0.0.1:")
        return explicit

    mig_user = vals.get("POSTGRES_MIGRATOR_USER", "homeguard_migrator").strip() or "homeguard_migrator"
    mig_pw = vals.get("POSTGRES_MIGRATOR_PASSWORD", "").strip()
    db_name = vals.get("POSTGRES_DB", "homeguard").strip() or "homeguard"
    if not mig_pw:
        raise ValueError(
            "POSTGRES_MIGRATOR_PASSWORD trong .env đang trống và không có --pg-url. "
            "Hãy điền mật khẩu vào .env hoặc truyền --pg-url."
        )
    return f"postgresql+psycopg://{quote_plus(mig_user)}:{quote_plus(mig_pw)}@{host_override}:{port_override}/{db_name}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate SQLite data safely into PostgreSQL")
    parser.add_argument("--sqlite", type=Path, default=Path("data/homeguard.db"))
    parser.add_argument("--pg-url", type=str, default="")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()

    pg_url = args.pg_url.strip()
    if not pg_url:
        try:
            pg_url = _resolve_pg_url_from_env(host_override=args.host, port_override=args.port)
        except ValueError as exc:
            print(f"[ERROR] {exc}")
            return 1

    return migrate(args.sqlite, pg_url, verify_only=args.verify_only)


if __name__ == "__main__":
    sys.exit(main())
