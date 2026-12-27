"""Rule engine evaluating alert severity, Zone priority, per-camera schedules, Maintenance, snooze, and cooldown."""

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple
from zoneinfo import ZoneInfo

from app.models import Camera, SystemState


DEFAULT_MODE_PROFILES: Dict[str, Dict[str, Any]] = {
    "home": {
        "cooldown_multiplier": 1.0,
        "escalation_delay_minutes": 5,
        "loitering_threshold_seconds": 120,
        "fall_min_confidence": 0.75,
        "vision_enabled": False,
        "tamper_alert_enabled": True,
        "notify_min_level": "RED",
    },
    "away": {
        "cooldown_multiplier": 1.0,
        "escalation_delay_minutes": 3,
        "loitering_threshold_seconds": 90,
        "fall_min_confidence": 0.75,
        "vision_enabled": True,
        "tamper_alert_enabled": True,
        "notify_min_level": "YELLOW",
    },
    "night": {
        "cooldown_multiplier": 1.0,
        "escalation_delay_minutes": 3,
        "loitering_threshold_seconds": 75,
        "fall_min_confidence": 0.75,
        "vision_enabled": True,
        "tamper_alert_enabled": True,
        "notify_min_level": "YELLOW",
    },
    "guest": {
        "cooldown_multiplier": 1.5,
        "escalation_delay_minutes": 5,
        "loitering_threshold_seconds": 120,
        "fall_min_confidence": 0.75,
        "vision_enabled": True,
        "tamper_alert_enabled": True,
        "notify_min_level": "YELLOW",
    },
    "vacation": {
        "cooldown_multiplier": 0.5,
        "escalation_delay_minutes": 2,
        "loitering_threshold_seconds": 45,
        "fall_min_confidence": 0.70,
        "vision_enabled": True,
        "tamper_alert_enabled": True,
        "notify_min_level": "YELLOW",
    },
}


def get_effective_mode_profiles(state: Optional[SystemState]) -> Dict[str, Dict[str, Any]]:
    """Merge default mode profiles with custom JSON overrides saved on system_state."""
    merged: Dict[str, Dict[str, Any]] = {
        k: dict(v) for k, v in DEFAULT_MODE_PROFILES.items()
    }
    if state is None or not getattr(state, "mode_profiles_json", None):
        return merged
    try:
        custom = json.loads(state.mode_profiles_json or "{}")
    except (ValueError, TypeError):
        return merged
    if not isinstance(custom, dict):
        return merged
    for mode_key, override in custom.items():
        if mode_key in merged and isinstance(override, dict):
            for field, val in override.items():
                if field in merged[mode_key] and val is not None:
                    merged[mode_key][field] = val
    return merged


def get_mode_profile(state: Optional[SystemState], mode: str) -> Dict[str, Any]:
    profiles = get_effective_mode_profiles(state)
    return profiles.get(mode, profiles["away"])


@dataclass
class CameraScheduleMatch:
    rule_name: Optional[str] = None
    conf_override: Optional[float] = None
    fall_override: Optional[bool] = None
    notify_level_min: Optional[str] = None


def evaluate_camera_schedule(
    camera_schedule_json: Optional[str],
    now_utc: datetime,
    tz_name: str = "Asia/Ho_Chi_Minh",
) -> CameraScheduleMatch:
    """Resolve active per-camera schedule override in Asia/Ho_Chi_Minh timezone."""
    if not camera_schedule_json:
        return CameraScheduleMatch()
    try:
        rules = json.loads(camera_schedule_json)
        if not isinstance(rules, list):
            return CameraScheduleMatch()
    except (ValueError, TypeError):
        return CameraScheduleMatch()

    local_now = _ensure_utc(now_utc).astimezone(ZoneInfo(tz_name))
    weekday = local_now.weekday()
    hhmm = local_now.strftime("%H:%M")

    for rule in rules:
        if not isinstance(rule, dict) or not rule.get("enabled", True):
            continue
        days = rule.get("days")
        if isinstance(days, list) and days and weekday not in days:
            continue
        start = str(rule.get("start") or "00:00")
        end = str(rule.get("end") or "23:59")
        in_window = (
            (start <= hhmm <= end)
            if start <= end
            else (hhmm >= start or hhmm <= end)
        )
        if in_window:
            return CameraScheduleMatch(
                rule_name=str(rule.get("name") or f"{start}-{end}"),
                conf_override=rule.get("conf_override"),
                fall_override=rule.get("fall_override"),
                notify_level_min=rule.get("notify_level_min"),
            )
    return CameraScheduleMatch()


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
    mode_profile: Optional[Dict[str, Any]] = None,
) -> Tuple[str, bool, str]:
    """Determine alert level (GREEN/YELLOW/RED) respecting modes, profiles, face trust, zones, maintenance, snooze & cooldown."""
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
    elif house_mode == "vacation":
        alert_level = "RED"
    elif house_mode == "guest":
        alert_level = "YELLOW"
    else:
        alert_level = "RED" if house_mode == "away" else "YELLOW"

    # Strict forbidden zones keep RED even in guest mode; common/unknown faces drop to YELLOW in guest mode
    if house_mode == "guest":
        if zone_priority_override == "RED":
            alert_level = "RED"
        elif alert_level == "RED":
            alert_level = "YELLOW"

    if zone_priority_override == "YELLOW" and house_mode not in {"away", "vacation"} and alert_level == "RED":
        alert_level = "YELLOW"

    prof = mode_profile or DEFAULT_MODE_PROFILES.get(house_mode, DEFAULT_MODE_PROFILES["away"])
    min_notify = str(prof.get("notify_min_level") or "YELLOW").upper()
    if min_notify == "RED" and alert_level == "YELLOW":
        return (
            alert_level,
            False,
            f"Profile '{house_mode}' chỉ thông báo từ mức RED",
        )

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

    cd_mult = float(prof.get("cooldown_multiplier", 1.0) or 1.0)
    effective_cooldown = max(0, int(round(camera.cooldown_seconds * cd_mult)))
    if camera.last_alert_at is not None:
        last_alert = _ensure_utc(camera.last_alert_at)
        elapsed = (now - last_alert).total_seconds()
        if elapsed < effective_cooldown:
            remaining = int(effective_cooldown - elapsed)
            return (
                alert_level,
                False,
                f"Cooldown active ({remaining}s remaining)",
            )

    return alert_level, True, f"Alert {alert_level} triggered in '{house_mode}' mode"


def compute_offline_risk_and_behavior(
    *,
    house_mode: str,
    alert_level: str,
    person_count: int,
    now_utc: datetime,
    tz_name: str = "Asia/Ho_Chi_Minh",
    face_trust_level: Optional[str] = None,
    matched_faces: Optional[list] = None,
    zone_priority_override: Optional[str] = None,
    pose_fall_score: Optional[float] = None,
    pose_fall_confirmed: bool = False,
    loitering_detected: bool = False,
    crossed_in: int = 0,
    crossed_out: int = 0,
    package_detected: bool = False,
    package_missing_alert: bool = False,
    tamper_flags: Optional[list] = None,
    spoof_risk_score: Optional[float] = None,
    transient_single_frame: bool = False,
    suggested_face_id: Optional[int] = None,
) -> Tuple[int, str, bool]:
    """Tier-1 deterministic offline risk_score (0..100), behavior_tag & ambiguity flag (0 LLM tokens)."""
    t_flags = tamper_flags or []
    m_faces = matched_faces or []
    local_hhmm = _ensure_utc(now_utc).astimezone(ZoneInfo(tz_name)).strftime("%H:%M")
    is_late_night_vn = local_hhmm >= "22:30" or local_hhmm <= "05:30"

    if t_flags:
        return min(100, 88 + (6 if is_late_night_vn else 0)), "tamper_alert", False

    if pose_fall_confirmed or (pose_fall_score is not None and pose_fall_score >= 0.78):
        return 94, "fall_suspected", False

    if package_missing_alert:
        return min(100, 86 + (6 if is_late_night_vn else 0)), "package_event", True

    if person_count <= 0:
        if package_detected:
            return 35, "package_event", False
        return 5, "general_alert", False

    if face_trust_level == "GREEN" or alert_level == "GREEN":
        return 12, "family_activity", False

    if transient_single_frame:
        return 22, "possible_false_positive", False

    # Base score from mode & alert_level
    score = 68 if alert_level == "RED" else 42
    if house_mode in {"vacation", "away"}:
        score += 8
    elif house_mode == "night":
        score += 10

    if is_late_night_vn:
        score += 12

    behavior = "general_alert"
    ambiguous = False

    if zone_priority_override == "RED":
        score = max(score, 82)
        behavior = "intrusion_forbidden"
        ambiguous = True
    elif loitering_detected:
        score = max(score + 14, 78)
        behavior = "loitering"
        ambiguous = True
    elif package_detected:
        behavior = "package_event"
        score = max(score, 48)
        ambiguous = True
    elif crossed_out > 0 and crossed_in == 0 and zone_priority_override != "RED":
        behavior = "passerby"
        score = min(score, 52)
    elif crossed_in > 0:
        score += 8
        ambiguous = True

    if pose_fall_score is not None and 0.45 <= pose_fall_score < 0.78:
        behavior = "fall_suspected"
        score = max(score, 66)
        ambiguous = True

    if spoof_risk_score is not None and spoof_risk_score >= 0.48:
        score += 14
        ambiguous = True

    face_reasons = {str(f.get("reason") or "") for f in m_faces if isinstance(f, dict)}
    if "ambiguous_face" in face_reasons or "possible_spoof" in face_reasons or suggested_face_id is not None:
        ambiguous = True
    if "face_not_visible" in face_reasons or "unknown_face" in face_reasons:
        if alert_level == "RED":
            ambiguous = True

    final_score = max(0, min(100, int(round(score))))
    return final_score, behavior, ambiguous
