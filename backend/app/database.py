"""SQLite database engine, session management, and safe Phase 2 + Phase 3 migration."""

import logging
from contextlib import contextmanager
from typing import Dict, Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

connect_args = {}
if settings.database_url.startswith("sqlite"):
    connect_args["check_same_thread"] = False

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
)


if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        """Enable WAL mode and foreign keys for better concurrency on SQLite."""
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Base class for SQLAlchemy ORM models."""


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def db_session() -> Generator[Session, None, None]:
    """Context manager for background services (FTP, Telegram, Retention, Scheduler)."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _migrate_sqlite_columns() -> None:
    """Safely add Phase 2 & Phase 3 columns to existing SQLite tables via PRAGMA table_info."""
    if not settings.database_url.startswith("sqlite"):
        return

    migrations: Dict[str, Dict[str, str]] = {
        "system_state": {
            "face_match_threshold": "FLOAT NOT NULL DEFAULT 0.363",
            "schedule_notify_telegram": "BOOLEAN NOT NULL DEFAULT 1",
            "vision_provider": "VARCHAR(32) NOT NULL DEFAULT 'mock'",
            "vision_model": "VARCHAR(120) NOT NULL DEFAULT 'gemini-2.5-flash'",
            "vision_enable_on_yellow": "BOOLEAN NOT NULL DEFAULT 0",
            "vision_daily_date": "VARCHAR(16)",
            "vision_daily_calls": "INTEGER NOT NULL DEFAULT 0",
        },
        "cameras": {
            "roi_polygons_json": "TEXT NOT NULL DEFAULT '[]'",
            "heartbeat_enabled": "BOOLEAN NOT NULL DEFAULT 1",
            "offline_timeout_minutes": "INTEGER NOT NULL DEFAULT 15",
            "last_seen_at": "DATETIME",
            "is_offline": "BOOLEAN NOT NULL DEFAULT 0",
            "offline_alerted_at": "DATETIME",
            "snoozed_until": "DATETIME",
            "fall_detection_enabled": "BOOLEAN NOT NULL DEFAULT 0",
            "last_fall_alert_at": "DATETIME",
            "last_vision_call_at": "DATETIME",
        },
        "events": {
            "matched_faces_json": "TEXT NOT NULL DEFAULT '[]'",
            "acknowledged": "BOOLEAN NOT NULL DEFAULT 0",
            "acknowledged_at": "DATETIME",
            "acknowledged_by": "VARCHAR(64)",
            "ai_description": "TEXT NOT NULL DEFAULT ''",
            "risk_hint": "VARCHAR(16)",
            "fall_detected": "BOOLEAN NOT NULL DEFAULT 0",
            "fall_confidence": "FLOAT",
            "fall_reason_vi": "TEXT",
            "vision_provider": "VARCHAR(32)",
            "vision_model": "VARCHAR(120)",
            "vision_latency_ms": "INTEGER",
        },
    }

    with engine.begin() as conn:
        for table_name, columns in migrations.items():
            rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            existing_cols = {row[1] for row in rows}
            for col_name, col_def in columns.items():
                if col_name not in existing_cols:
                    logger.info("Migrating SQLite table %s: adding column %s", table_name, col_name)
                    conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")
                    )


def init_db() -> None:
    """Create all tables, run safe column migrations, and ensure default system state."""
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _migrate_sqlite_columns()

    with db_session() as db:
        state = db.query(models.SystemState).filter(models.SystemState.id == 1).first()
        if state is None:
            db.add(
                models.SystemState(
                    id=1,
                    house_mode=settings.default_house_mode,
                    face_match_threshold=settings.face_match_threshold,
                    schedule_notify_telegram=settings.schedule_notify_telegram,
                    vision_provider=settings.vision_llm_provider,
                    vision_model=settings.vision_llm_model,
                    vision_enable_on_yellow=settings.vision_enable_on_yellow,
                    updated_by="system",
                )
            )
