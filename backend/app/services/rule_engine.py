"""Rule engine evaluating alert severity, Zone priority, Maintenance Mode, snooze, and cooldown (Phase 6)."""

from datetime import datetime, timezone
from typing import Optional, Tuple

from app.models import Camera


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def evaluate_alert(
    house_mode: str,
    person_count: int,
    camera: Camera,
    now: datetime,
    face_trust_level: Optional[str] = None,
    zone_priority_override: Optional[str] = None,
    notify_on_green: bool = False,
    system_maintenance_until: Optional[datetime] = None,
    system_maintenance_note: str = "",
) -> Tuple[str, bool, str]:
    """Determine alert level (GREEN/YELLOW/RED) respecting face trust, zones, maintenance, snooze & cooldown."""
    if person_count <= 0:
        return "GREEN", False, "No person detected"

    if house_mode == "home" and zone_priority_override is None:
        return "GREEN", False, "House mode is 'home'; alert suppressed"

    if face_trust_level in {"GREEN", "YELLOW", "RED"}:
        alert_level = face_trust_level
        if alert_level == "GREEN" and not notify_on_green:
            return "GREEN", False, "Known family member (GREEN); alert suppressed"
    elif zone_priority_override in {"YELLOW", "RED"}:
        alert_level = zone_priority_override
    else:
        alert_level = "RED" if house_mode == "away" else "YELLOW"

    if zone_priority_override == "YELLOW" and house_mode != "away" and alert_level == "RED":
        alert_level = "YELLOW"

    # Whole-house or per-camera Maintenance Mode suppresses Telegram notifications while keeping logs
    if system_maintenance_until is not None:
        sys_maint = _ensure_utc(system_maintenance_until)
        if now < sys_maint:
            note_s = f" ({system_maintenance_note})" if system_maintenance_note else ""
            return (
                alert_level,
                False,
                f"Toàn nhà đang Bảo trì đến {sys_maint.strftime('%H:%M UTC')}{note_s}",
            )

    if camera.maintenance_until is not None:
        cam_maint = _ensure_utc(camera.maintenance_until)
        if now < cam_maint:
            note_s = f" ({camera.maintenance_note})" if camera.maintenance_note else ""
            return (
                alert_level,
                False,
                f"Camera đang Bảo trì đến {cam_maint.strftime('%H:%M UTC')}{note_s}",
            )

    if camera.snoozed_until is not None:
        snooze_dt = _ensure_utc(camera.snoozed_until)
        if now < snooze_dt:
            return (
                alert_level,
                False,
                f"Camera snoozed until {snooze_dt.strftime('%H:%M UTC')}",
            )

    if camera.last_alert_at is not None:
        last_alert = _ensure_utc(camera.last_alert_at)
        elapsed = (now - last_alert).total_seconds()
        if elapsed < camera.cooldown_seconds:
            remaining = int(camera.cooldown_seconds - elapsed)
            return (
                alert_level,
                False,
                f"Cooldown active ({remaining}s remaining)",
            )

    return alert_level, True, f"Alert {alert_level} triggered in '{house_mode}' mode"
