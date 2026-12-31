"""Active Presence Session & Smart Cooldown Manager (Anti-Spam for continuous human movement).

Solves the real-world family surveillance problem:
- When a homeowner watches TV or walks back and forth repeatedly in `home`/`guest` mode,
  merges all frames into ONE active presence session (no spam events, no repeated Gemini calls,
  no repeated Web Push notifications) until the scene is empty for `PRESENCE_ABSENCE_RESET_SEC`.
- In `away`/`night`/`vacation` mode, merges continuous pacing into the same active incident/event,
  escalates to `loitering` past `PRESENCE_LOITERING_SEC`, and sends periodic reminders every
  `PRESENCE_INTRUDER_REALERT_SEC` instead of flooding dozens of cards.
- ALWAYS breaks cooldown immediately (Safety Bypass) on:
  1. `fall_detected` (critical for elderly care!)
  2. `person_count` increase or new unknown person appearing alongside known family
  3. New forbidden/warning ROI zone hit
  4. Camera `tamper` or `package_missing`
  5. `house_mode` transition (e.g., `home` -> `away`/`night`)
  6. `force_analyze=True` (Test Simulator "Luôn chạy AI" always bypasses cooldown)
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional, Set

from app.config import get_settings


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def format_duration_vi(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    if sec < 60:
        return f"{sec} giây"
    mins = sec // 60
    rem = sec % 60
    if mins < 60:
        return f"{mins} phút" if rem < 15 else f"{mins} phút {rem} giây"
    hrs = mins // 60
    rem_m = mins % 60
    return f"{hrs} giờ {rem_m} phút" if rem_m else f"{hrs} giờ"


@dataclass
class PresenceSession:
    camera_id: str
    state: str = "IDLE"  # IDLE | ACTIVE
    house_mode: str = "away"
    started_at: Optional[datetime] = None
    last_seen_at: Optional[datetime] = None
    last_alert_at: Optional[datetime] = None
    last_llm_at: Optional[datetime] = None
    active_event_id: Optional[int] = None
    known_faces: Set[str] = field(default_factory=set)
    max_person_count: int = 0
    had_unknown: bool = False
    roi_zones_hit: Set[str] = field(default_factory=set)
    frame_updates: int = 0
    loitering_flagged: bool = False


@dataclass
class PresenceDecision:
    action: str  # new_event | merge_suppress | merge_realert | bypass_escalate | idle_no_person
    session_state: str  # IDLE | ACTIVE
    dwell_seconds: float = 0.0
    active_event_id: Optional[int] = None
    bypass_reasons: List[str] = field(default_factory=list)
    allow_llm: bool = True
    allow_notify: bool = True
    loitering_escalated: bool = False
    frame_updates: int = 1
    known_faces_in_session: List[str] = field(default_factory=list)
    summary_tag_vi: str = "Vừa mới xuất hiện"

    @property
    def is_suppressed(self) -> bool:
        return self.action == "merge_suppress"

    @property
    def is_bypass(self) -> bool:
        return self.action == "bypass_escalate" or bool(self.bypass_reasons)


class PresenceManager:
    """Thread-safe per-camera Active Presence Session tracker."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sessions: Dict[str, PresenceSession] = {}

    def get_session_snapshot(self, camera_id: str) -> Dict[str, object]:
        with self._lock:
            s = self._sessions.get(camera_id)
            if s is None:
                return {"camera_id": camera_id, "state": "IDLE", "active_event_id": None}
            return {
                "camera_id": s.camera_id,
                "state": s.state,
                "house_mode": s.house_mode,
                "started_at": s.started_at.isoformat() if s.started_at else None,
                "last_seen_at": s.last_seen_at.isoformat() if s.last_seen_at else None,
                "active_event_id": s.active_event_id,
                "known_faces": sorted(s.known_faces),
                "max_person_count": s.max_person_count,
                "had_unknown": s.had_unknown,
                "roi_zones_hit": sorted(s.roi_zones_hit),
                "frame_updates": s.frame_updates,
                "loitering_flagged": s.loitering_flagged,
            }

    def bind_event_id(self, camera_id: str, event_id: int) -> None:
        with self._lock:
            sess = self._sessions.get(camera_id)
            if sess is not None and sess.state == "ACTIVE":
                sess.active_event_id = int(event_id)

    def reset_camera(self, camera_id: str) -> None:
        with self._lock:
            self._sessions.pop(camera_id, None)

    def reset_all(self) -> None:
        with self._lock:
            self._sessions.clear()

    def evaluate(
        self,
        *,
        camera_id: str,
        now: datetime,
        house_mode: str,
        person_count: int,
        known_face_names: Iterable[str] = (),
        has_unknown: bool = False,
        roi_zones_hit: Iterable[str] = (),
        zone_priority_override: Optional[str] = None,
        fall_detected: bool = False,
        tamper_detected: bool = False,
        package_missing: bool = False,
        alert_level: str = "GREEN",
        force_analyze: bool = False,
    ) -> PresenceDecision:
        settings = get_settings()
        now_utc = _ensure_utc(now)
        known_set = {str(n).strip() for n in known_face_names if str(n).strip()}
        roi_set = {str(z).strip() for z in roi_zones_hit if str(z).strip()}
        has_critical_signal = bool(fall_detected or tamper_detected or package_missing)

        if not settings.presence_enabled or force_analyze:
            reasons = ["force_ai"] if force_analyze else []
            return PresenceDecision(
                action="new_event",
                session_state="ACTIVE" if (person_count > 0 or has_critical_signal) else "IDLE",
                dwell_seconds=0.0,
                active_event_id=None,
                bypass_reasons=reasons,
                allow_llm=True,
                allow_notify=True,
                frame_updates=1,
                known_faces_in_session=sorted(known_set),
                summary_tag_vi="Kiểm thử trực tiếp (bỏ qua cooldown)" if force_analyze else "Vừa mới xuất hiện",
            )

        absence_reset = max(30, int(settings.presence_absence_reset_sec))
        home_cd = max(60, int(settings.presence_home_cooldown_sec))
        steady_cd = max(30, int(settings.presence_steady_cooldown_sec))
        intruder_realert = max(30, int(settings.presence_intruder_realert_sec))
        loiter_sec = max(20, int(settings.presence_loitering_sec))

        with self._lock:
            sess = self._sessions.get(camera_id)

            # Empty frame: check if active session has expired by absence
            if person_count <= 0 and not has_critical_signal:
                if sess is not None and sess.state == "ACTIVE" and sess.last_seen_at is not None:
                    absent_for = (now_utc - _ensure_utc(sess.last_seen_at)).total_seconds()
                    if absent_for >= absence_reset:
                        sess.state = "IDLE"
                        sess.active_event_id = None
                        sess.known_faces.clear()
                        sess.roi_zones_hit.clear()
                        sess.max_person_count = 0
                        sess.had_unknown = False
                        sess.frame_updates = 0
                        sess.loitering_flagged = False
                return PresenceDecision(
                    action="idle_no_person",
                    session_state=sess.state if sess else "IDLE",
                    dwell_seconds=0.0,
                    active_event_id=sess.active_event_id if (sess and sess.state == "ACTIVE") else None,
                    allow_llm=False,
                    allow_notify=False,
                    frame_updates=sess.frame_updates if sess else 0,
                    summary_tag_vi="Không có người trong khung hình",
                )

            # Check whether to start a brand new ACTIVE session
            session_expired = (
                sess is None
                or sess.state != "ACTIVE"
                or sess.last_seen_at is None
                or (now_utc - _ensure_utc(sess.last_seen_at)).total_seconds() >= absence_reset
            )
            if session_expired:
                new_sess = PresenceSession(
                    camera_id=camera_id,
                    state="ACTIVE",
                    house_mode=house_mode,
                    started_at=now_utc,
                    last_seen_at=now_utc,
                    last_alert_at=now_utc,
                    last_llm_at=now_utc,
                    active_event_id=None,
                    known_faces=set(known_set),
                    max_person_count=max(0, int(person_count)),
                    had_unknown=bool(has_unknown),
                    roi_zones_hit=set(roi_set),
                    frame_updates=1,
                    loitering_flagged=False,
                )
                self._sessions[camera_id] = new_sess
                return PresenceDecision(
                    action="new_event",
                    session_state="ACTIVE",
                    dwell_seconds=0.0,
                    active_event_id=None,
                    bypass_reasons=[],
                    allow_llm=True,
                    allow_notify=True,
                    frame_updates=1,
                    known_faces_in_session=sorted(new_sess.known_faces),
                    summary_tag_vi="Vừa mới xuất hiện",
                )

            # --- Existing ACTIVE session: check Safety Bypasses FIRST ---
            assert sess is not None and sess.started_at is not None
            dwell_sec = max(0.0, (now_utc - _ensure_utc(sess.started_at)).total_seconds())
            bypass_reasons: List[str] = []

            if fall_detected:
                bypass_reasons.append("fall_detected")
            if tamper_detected:
                bypass_reasons.append("tamper_detected")
            if package_missing:
                bypass_reasons.append("package_missing")
            if house_mode != sess.house_mode:
                bypass_reasons.append("house_mode_changed")
            if person_count > sess.max_person_count:
                bypass_reasons.append("person_count_increased")
            if has_unknown and not sess.had_unknown and len(sess.known_faces) > 0:
                bypass_reasons.append("new_unknown_person")

            new_rois = roi_set - sess.roi_zones_hit
            if new_rois and zone_priority_override in {"RED", "YELLOW"}:
                bypass_reasons.append("new_forbidden_roi")
            elif zone_priority_override == "RED" and not sess.roi_zones_hit and roi_set:
                bypass_reasons.append("new_forbidden_roi")

            # Refresh session telemetry
            sess.last_seen_at = now_utc
            sess.frame_updates += 1
            sess.known_faces.update(known_set)
            sess.max_person_count = max(sess.max_person_count, int(person_count))
            sess.had_unknown = sess.had_unknown or bool(has_unknown)
            sess.roi_zones_hit.update(roi_set)
            sess.house_mode = house_mode

            if bypass_reasons:
                sess.last_alert_at = now_utc
                sess.last_llm_at = now_utc
                dur_txt = format_duration_vi(dwell_sec)
                return PresenceDecision(
                    action="bypass_escalate",
                    session_state="ACTIVE",
                    dwell_seconds=dwell_sec,
                    active_event_id=sess.active_event_id,
                    bypass_reasons=bypass_reasons,
                    allow_llm=True,
                    allow_notify=True,
                    loitering_escalated=sess.loitering_flagged,
                    frame_updates=sess.frame_updates,
                    known_faces_in_session=sorted(sess.known_faces),
                    summary_tag_vi=f"Phá cooldown khẩn ({', '.join(bypass_reasons)}) sau {dur_txt}",
                )

            # --- No Safety Bypass: apply Smart Cooldown based on house_mode ---
            since_last_alert = (
                (now_utc - _ensure_utc(sess.last_alert_at)).total_seconds()
                if sess.last_alert_at is not None
                else 999999.0
            )
            dur_txt = format_duration_vi(dwell_sec)

            if house_mode in {"home", "guest"}:
                # Known family or low-risk home scene: suppress spam events/LLM/Push
                effective_cd = home_cd if (sess.known_faces or alert_level == "GREEN") else steady_cd
                if since_last_alert < effective_cd or alert_level == "GREEN":
                    who = ", ".join(sorted(sess.known_faces)) if sess.known_faces else "Có người"
                    tag = (
                        f"{who} đang sinh hoạt liên tục {dur_txt}"
                        if dwell_sec >= 20
                        else f"{who} đang ở trong phòng"
                    )
                    return PresenceDecision(
                        action="merge_suppress",
                        session_state="ACTIVE",
                        dwell_seconds=dwell_sec,
                        active_event_id=sess.active_event_id,
                        bypass_reasons=[],
                        allow_llm=False,
                        allow_notify=False,
                        loitering_escalated=False,
                        frame_updates=sess.frame_updates,
                        known_faces_in_session=sorted(sess.known_faces),
                        summary_tag_vi=tag,
                    )

                # Cooldown elapsed for non-GREEN yellow/guest scene: gentle periodic update
                sess.last_alert_at = now_utc
                sess.last_llm_at = now_utc
                return PresenceDecision(
                    action="merge_realert",
                    session_state="ACTIVE",
                    dwell_seconds=dwell_sec,
                    active_event_id=sess.active_event_id,
                    bypass_reasons=[],
                    allow_llm=True,
                    allow_notify=True,
                    loitering_escalated=False,
                    frame_updates=sess.frame_updates,
                    known_faces_in_session=sorted(sess.known_faces),
                    summary_tag_vi=f"Vẫn đang có mặt sau {dur_txt}",
                )

            # Security modes: away / night / vacation
            loiter_now = dwell_sec >= loiter_sec and alert_level != "GREEN"
            first_loiter_hit = loiter_now and not sess.loitering_flagged
            if loiter_now:
                sess.loitering_flagged = True

            if first_loiter_hit or since_last_alert >= intruder_realert:
                sess.last_alert_at = now_utc
                sess.last_llm_at = now_utc
                tag = (
                    f"Lảng vảng liên tục {dur_txt}"
                    if loiter_now
                    else f"Tiếp tục di chuyển trong khu vực ({dur_txt})"
                )
                return PresenceDecision(
                    action="merge_realert",
                    session_state="ACTIVE",
                    dwell_seconds=dwell_sec,
                    active_event_id=sess.active_event_id,
                    bypass_reasons=["loitering_threshold"] if first_loiter_hit else [],
                    allow_llm=True,
                    allow_notify=True,
                    loitering_escalated=loiter_now,
                    frame_updates=sess.frame_updates,
                    known_faces_in_session=sorted(sess.known_faces),
                    summary_tag_vi=tag,
                )

            tag = (
                f"Lảng vảng liên tục {dur_txt}"
                if loiter_now
                else f"Đang di chuyển trong cùng phiên ({dur_txt})"
            )
            return PresenceDecision(
                action="merge_suppress",
                session_state="ACTIVE",
                dwell_seconds=dwell_sec,
                active_event_id=sess.active_event_id,
                bypass_reasons=[],
                allow_llm=False,
                allow_notify=False,
                loitering_escalated=loiter_now,
                frame_updates=sess.frame_updates,
                known_faces_in_session=sorted(sess.known_faces),
                summary_tag_vi=tag,
            )


_PRESENCE_MANAGER: Optional[PresenceManager] = None
_PRESENCE_LOCK = threading.Lock()


def get_presence_manager() -> PresenceManager:
    global _PRESENCE_MANAGER
    if _PRESENCE_MANAGER is None:
        with _PRESENCE_LOCK:
            if _PRESENCE_MANAGER is None:
                _PRESENCE_MANAGER = PresenceManager()
    return _PRESENCE_MANAGER
