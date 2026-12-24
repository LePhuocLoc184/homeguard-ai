"""Phase 3 (F20): Shared 'Quản gia AI' natural-language assistant service.

Used by both the Telegram text handler and the Web Dashboard /api/assistant/ask endpoint.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session, joinedload

from app.ai_pipeline.vision_llm import get_vision_llm_service
from app.config import get_settings
from app.models import Camera, Event, SystemState
from app.services.auth_service import sign_media_url
from app.services.camera_service import to_storage_url


def _normalize_vi(text: str) -> str:
    """Lowercase and strip Vietnamese diacritics for resilient intent/camera matching."""
    nfkd = unicodedata.normalize("NFKD", text.lower())
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return stripped.replace("đ", "d")


def _fmt_local(dt: Optional[datetime], tz_name: str) -> str:
    if dt is None:
        return "chưa có dữ liệu"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ZoneInfo(tz_name)).strftime("%H:%M %d/%m/%Y")


@dataclass
class AssistantReply:
    """Result returned by Quản gia AI for both Telegram and Web."""

    answer_vi: str
    intent: str
    snapshot_paths: List[Path] = field(default_factory=list)
    snapshot_urls: List[str] = field(default_factory=list)
    pending_action: Optional[Dict[str, Any]] = None


class AssistantService:
    """Processes Vietnamese natural-language questions about home security."""

    def __init__(self) -> None:
        self._settings = get_settings()

    def _detect_mode_intent(self, norm_q: str) -> Optional[str]:
        if any(p in norm_q for p in ("ve nha", "o nha", "tat canh bao", "che do home")):
            return "home"
        if any(p in norm_q for p in ("ngu dem", "di ngu", "che do night", "ban dem")):
            return "night"
        if any(p in norm_q for p in ("co khach", "che do guest", "tiep khach")):
            return "guest"
        if any(p in norm_q for p in ("du lich", "vang dai ngay", "che do vacation", "di xa")):
            return "vacation"
        if any(p in norm_q for p in ("di vang", "vang nha", "ra ngoai", "che do away")):
            return "away"
        return None

    def _match_cameras(
        self, cameras: List[Camera], norm_q: str, explicit_camera_id: Optional[str]
    ) -> List[Camera]:
        if explicit_camera_id:
            return [c for c in cameras if c.id == explicit_camera_id]

        matched: List[Camera] = []
        for cam in cameras:
            cam_name_norm = _normalize_vi(cam.name)
            cam_loc_norm = _normalize_vi(cam.location or "")
            cam_id_norm = _normalize_vi(cam.id)
            if (
                (cam_name_norm and cam_name_norm in norm_q)
                or (cam_loc_norm and cam_loc_norm in norm_q)
                or (cam_id_norm and cam_id_norm in norm_q)
            ):
                matched.append(cam)
        return matched

    def _handle_event_history(
        self, db: Session, norm_q: str, matched_cams: List[Camera]
    ) -> AssistantReply:
        tz = ZoneInfo(self._settings.timezone)
        local_now = datetime.now(timezone.utc).astimezone(tz)

        if "hom nay" in norm_q or "trong ngay" in norm_q:
            start_local = datetime.combine(local_now.date(), time.min, tzinfo=tz)
            period_label = f"hôm nay ({local_now.strftime('%d/%m')})"
        elif "vua nay" in norm_q or "moi day" in norm_q or "gan day" in norm_q:
            start_local = local_now - timedelta(hours=3)
            period_label = "3 giờ gần nhất"
        else:
            start_local = local_now - timedelta(hours=24)
            period_label = "24 giờ qua"

        start_utc = start_local.astimezone(timezone.utc)
        query = (
            db.query(Event)
            .options(joinedload(Event.camera))
            .filter(Event.created_at >= start_utc, Event.deleted_at.is_(None))
        )
        if matched_cams:
            query = query.filter(Event.camera_id.in_([c.id for c in matched_cams]))

        if "do" in norm_q or "red" in norm_q or "nguy hiem" in norm_q:
            query = query.filter(Event.alert_level == "RED")
        elif "te nga" in norm_q or "nga" in norm_q:
            query = query.filter(Event.fall_detected.is_(True))

        events = query.order_by(Event.created_at.desc()).limit(20).all()
        if not events:
            return AssistantReply(
                answer_vi=f"Trong {period_label}, hệ thống chưa ghi nhận sự kiện nào khớp yêu cầu.",
                intent="event_history",
            )

        red_cnt = sum(1 for e in events if e.alert_level == "RED")
        yellow_cnt = sum(1 for e in events if e.alert_level == "YELLOW")
        green_cnt = sum(1 for e in events if e.alert_level == "GREEN")
        fall_cnt = sum(1 for e in events if e.fall_detected)

        lines = [
            f"Thống kê {period_label}: {len(events)} sự kiện gần nhất "
            f"(RED: {red_cnt}, YELLOW: {yellow_cnt}, GREEN: {green_cnt}"
            + (f", Té ngã: {fall_cnt}" if fall_cnt else "")
            + ")."
        ]
        for ev in events[:5]:
            cam_name = ev.camera.name if ev.camera else ev.camera_id
            t_str = _fmt_local(ev.created_at, self._settings.timezone)
            desc = ev.ai_description or ev.notes or f"{ev.person_count} người"
            lines.append(f"- [{ev.alert_level}] {t_str} | {cam_name}: {desc}")

        latest_paths: List[Path] = []
        latest_urls: List[str] = []
        if events[0].annotated_image_path and Path(events[0].annotated_image_path).exists():
            latest_paths.append(Path(events[0].annotated_image_path))
            url = sign_media_url(to_storage_url(events[0].annotated_image_path))
            if url:
                latest_urls.append(url)

        return AssistantReply(
            answer_vi="\n".join(lines),
            intent="event_history",
            snapshot_paths=latest_paths,
            snapshot_urls=latest_urls,
        )

    def _handle_live_snapshot(
        self,
        db: Session,
        state: SystemState,
        question: str,
        target_cams: List[Camera],
    ) -> AssistantReply:
        if not target_cams:
            return AssistantReply(
                answer_vi="Hiện chưa có camera nào đang hoạt động để kiểm tra.",
                intent="live_snapshot",
            )

        now = datetime.now(timezone.utc)
        stale_delta = timedelta(minutes=max(self._settings.snapshot_stale_minutes, 1))
        vision = get_vision_llm_service()

        answers: List[str] = []
        paths: List[Path] = []
        urls: List[str] = []

        # Limit to 2 cameras per question to keep latency & quota under control
        for cam in target_cams[:2]:
            if not cam.last_snapshot_path or not Path(cam.last_snapshot_path).exists():
                status_note = " (Camera đang OFFLINE)" if cam.is_offline else ""
                answers.append(f"• {cam.name}{status_note}: Chưa có ảnh chụp nào trong hệ thống.")
                continue

            snap_path = Path(cam.last_snapshot_path)
            snap_dt = cam.last_snapshot_at or cam.last_seen_at
            time_str = _fmt_local(snap_dt, self._settings.timezone)

            warnings: List[str] = []
            if cam.is_offline:
                warnings.append("Camera đang OFFLINE")
            if snap_dt is not None:
                dt_utc = snap_dt if snap_dt.tzinfo else snap_dt.replace(tzinfo=timezone.utc)
                age_min = int((now - dt_utc).total_seconds() // 60)
                if (now - dt_utc) > stale_delta:
                    warnings.append(f"Ảnh đã cũ ({age_min} phút trước)")

            warn_text = f" [⚠️ {' • '.join(warnings)}]" if warnings else ""
            llm_ans = vision.answer_image_question(
                db=db,
                state=state,
                image_path=snap_path,
                question=question,
                camera_name=cam.name,
                captured_at_local=time_str,
            )
            answers.append(f"• {cam.name} (chụp lúc {time_str}){warn_text}:\n{llm_ans}")
            paths.append(snap_path)
            url = sign_media_url(to_storage_url(str(snap_path)))
            if url:
                urls.append(url)

        db.commit()
        return AssistantReply(
            answer_vi="\n\n".join(answers),
            intent="live_snapshot",
            snapshot_paths=paths,
            snapshot_urls=urls,
        )

    def answer_question(
        self,
        db: Session,
        question: str,
        explicit_camera_id: Optional[str] = None,
    ) -> AssistantReply:
        """Route a natural-language Vietnamese question to the right handler."""
        clean_q = re.sub(r"\s+", " ", question.strip())
        norm_q = _normalize_vi(clean_q)

        state = db.query(SystemState).filter(SystemState.id == 1).first()
        if state is None:
            state = SystemState(id=1, house_mode=self._settings.default_house_mode)
            db.add(state)
            db.flush()

        # 1. Mode change intent (NEVER silently disable security; require confirmation)
        target_mode = self._detect_mode_intent(norm_q)
        if target_mode is not None:
            mode_vi = {
                "home": "Ở NHÀ (tắt báo động)",
                "night": "NGỦ ĐÊM",
                "away": "VẮNG NHÀ",
                "guest": "CÓ KHÁCH",
                "vacation": "VẮNG DÀI NGÀY",
            }.get(target_mode, target_mode.upper())
            return AssistantReply(
                answer_vi=(
                    f"Tôi hiểu bạn muốn chuyển chế độ nhà sang **{mode_vi}**. "
                    "Để đảm bảo an toàn, vui lòng bấm nút xác nhận bên dưới."
                ),
                intent="mode_control",
                pending_action={"type": "set_mode", "target_mode": target_mode},
            )

        cameras = db.query(Camera).order_by(Camera.created_at.asc()).all()
        matched_cams = self._match_cameras(cameras, norm_q, explicit_camera_id)

        # 2. Event history intent
        history_keywords = (
            "hom nay",
            "vua nay",
            "moi day",
            "lich su",
            "su kien",
            "chuyen gi",
            "canh bao",
            "ai ghe",
            "bao nhieu",
            "may lan",
            "thong ke",
        )
        if any(kw in norm_q for kw in history_keywords):
            return self._handle_event_history(db, norm_q, matched_cams)

        # 3. Live snapshot / camera inspection intent
        live_keywords = (
            "co ai",
            "gio sao",
            "hien tai",
            "luc nay",
            "xem",
            "chup",
            "kiem tra",
            "trong the nao",
            "o dau",
        )
        if matched_cams or any(kw in norm_q for kw in live_keywords):
            target_cams = matched_cams if matched_cams else [c for c in cameras if c.is_active]
            return self._handle_live_snapshot(db, state, clean_q, target_cams)

        # 4. General help fallback
        active_cnt = sum(1 for c in cameras if c.is_active)
        return AssistantReply(
            answer_vi=(
                f"Chế độ nhà hiện tại: {state.house_mode.upper()} | Camera đang bật: {active_cnt}/{len(cameras)}.\n"
                "Bạn có thể hỏi tự nhiên như:\n"
                "• \"Cổng trước có ai không?\"\n"
                "• \"Hôm nay có cảnh báo đỏ nào không?\"\n"
                "• \"Tui về nhà rồi\" (sẽ hỏi xác nhận đổi chế độ)"
            ),
            intent="general",
        )


def get_assistant_service() -> AssistantService:
    return AssistantService()
