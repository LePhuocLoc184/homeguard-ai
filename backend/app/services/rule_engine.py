"""Rule engine evaluating alert severity (GREEN/YELLOW/RED), Zone priority, snooze, and cooldown."""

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
) -> Tuple[str, bool, str]:
    """Determine alert level (GREEN/YELLOW/RED) respecting face trust, zone rules, snooze & cooldown."""
    if person_count <= 0:
        return "GREEN", False, "No person detected"

    # If a specific zone explicitly triggered in 'home' mode (via active_modes), honor zone_priority_override;
    # otherwise suppress alerts in 'home' mode.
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

    # Warning zone caps unknown-person alert at YELLOW when in warning-only zone during night/home
    if zone_priority_override == "YELLOW" and house_mode != "away" and alert_level == "RED":
        alert_level = "YELLOW"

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
