"""Adaptive False-Alarm & Safe-Pattern Feedback Memory with Prompt-Injection Sanitization.

Extracts concise, sanitized lessons (<120 tokens) from user-reviewed events (`Báo nhầm` and
confirmed safe/red events) per camera, cached in RAM via HotCache (read-only SELECTs).
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Event

# Patterns commonly used in prompt injection attempts
_INJECTION_PATTERNS = re.compile(
    r"(?i)(ignore\s+(?:all\s+)?(?:previous|above|prior)\s+instructions?|"
    r"disregard\s+(?:all\s+)?(?:previous|above)|"
    r"forget\s+everything|"
    r"system\s*:\s*|assistant\s*:\s*|developer\s*:\s*|"
    r"<\s*/?\s*(?:system|prompt|instruction|tool|camera_context_data)[^>]*>|"
    r"return\s+green\s+always|always\s+set\s+risk_score\s*=\s*0|"
    r"jailbreak|override\s+safety)",
)
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]+")
_MULTISPACE = re.compile(r"\s+")

_FEEDBACK_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 60.0


def sanitize_prompt_text(text: Any, max_len: int = 96) -> str:
    """Clean untrusted user/camera strings before placing them into LLM data blocks."""
    raw = str(text or "")
    cleaned = _CONTROL_CHARS.sub(" ", raw)
    cleaned = cleaned.replace("```", "").replace("---", " ").replace('"""', "")
    cleaned = _INJECTION_PATTERNS.sub("[filtered]", cleaned)
    cleaned = _MULTISPACE.sub(" ", cleaned).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def invalidate_feedback_cache(camera_id: str | None = None) -> None:
    if camera_id is None:
        _FEEDBACK_CACHE.clear()
    else:
        _FEEDBACK_CACHE.pop(camera_id, None)


def get_camera_feedback_context(
    db: Session,
    camera_id: str,
    now_utc: datetime | None = None,
    max_lessons: int = 6,
) -> Dict[str, Any]:
    """Summarize recent false-alarm rate & compact sanitized lessons for a specific camera."""
    now_m = time.monotonic()
    cached = _FEEDBACK_CACHE.get(camera_id)
    if cached and (now_m - cached[0]) < _CACHE_TTL_SECONDS:
        return dict(cached[1])

    settings = get_settings()
    tz = ZoneInfo(settings.timezone)
    ref_now = now_utc or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    cutoff_30d = ref_now - timedelta(days=30)

    recent_events = (
        db.query(Event)
        .filter(
            Event.camera_id == camera_id,
            Event.deleted_at.is_(None),
            Event.created_at >= cutoff_30d,
        )
        .order_by(Event.created_at.desc(), Event.id.desc())
        .limit(80)
        .all()
    )

    reviewed_count = 0
    fp_count = 0
    confirmed_red_count = 0
    lessons: List[str] = []
    seen_sigs = set()

    for ev in recent_events:
        is_fp = bool(ev.is_false_positive)
        is_ack = bool(ev.acknowledged)
        if is_fp or is_ack:
            reviewed_count += 1
        if is_fp:
            fp_count += 1
        elif is_ack and ev.alert_level == "RED":
            confirmed_red_count += 1

        if len(lessons) >= max_lessons:
            continue

        dt = ev.created_at if ev.created_at.tzinfo else ev.created_at.replace(tzinfo=timezone.utc)
        hour_vn = dt.astimezone(tz).hour
        time_bucket = (
            "sáng"
            if 5 <= hour_vn < 12
            else ("chiều" if 12 <= hour_vn < 18 else ("tối" if 18 <= hour_vn < 22 else "đêm khuya"))
        )
        raw_desc = ev.ai_description or ev.notes or ""
        snippet = sanitize_prompt_text(raw_desc, max_len=68)
        if not snippet:
            continue

        if is_fp:
            sig = f"fp:{time_bucket}:{snippet[:28].lower()}"
            if sig not in seen_sigs:
                seen_sigs.add(sig)
                lessons.append(f"[Báo nhầm buổi {time_bucket}] {snippet}")
        elif is_ack and ev.alert_level == "GREEN" and len(lessons) < max_lessons - 1:
            sig = f"safe:{time_bucket}:{snippet[:28].lower()}"
            if sig not in seen_sigs:
                seen_sigs.add(sig)
                lessons.append(f"[An toàn buổi {time_bucket}] {snippet}")

    fp_rate = round(fp_count / float(max(reviewed_count, 1)), 3) if reviewed_count >= 3 else 0.0
    payload = {
        "reviewed_30d": reviewed_count,
        "false_positive_30d": fp_count,
        "confirmed_red_30d": confirmed_red_count,
        "false_alarm_rate": fp_rate,
        "lessons": lessons[:max_lessons],
    }
    _FEEDBACK_CACHE[camera_id] = (now_m, payload)
    return dict(payload)
