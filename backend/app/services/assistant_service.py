"""Phase 3-8 (F20): 'Quản gia AI' Hybrid Tool-Calling & Natural-Language Assistant Service.

Architecture:
1. Fast deterministic router for security mode changes (`home`/`away`/`night`/`guest`/`vacation` — ALWAYS requires user confirmation) and live camera photo inspection.
2. Safe Read-Only Python Tool Registry (`search_events`, `get_incidents`, `get_analytics_summary`, `get_camera_status`, `get_member_presence`):
   - NEVER executes raw SQL or LLM-generated SQL.
   - ALWAYS excludes soft-deleted events (`Event.deleted_at.is_(None)`).
   - Clamps `limit` strictly (`<= 15`) and signs every returned media path with `sign_media_url`.
3. JSON Tool-Calling Loop (max 2 steps) when `VISION_LLM_PROVIDER != "mock"` and multi-condition analysis is asked, with automatic deterministic fallback when offline/quota-exhausted/mock.
4. Short-term session memory (`6` turns, `30` min TTL in `HotCache`).
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import cast, or_, Text as SAText
from sqlalchemy.orm import Session, joinedload

from app.ai_pipeline.vision_llm import VisionLLMService, get_vision_llm_service
from app.config import get_settings
from app.models import Camera, Event, MemberPresence, SystemState
from app.services.auth_service import sign_media_url
from app.services.cache_service import get_hot_cache
from app.services.camera_service import to_storage_url
from app.services.event_service import list_incidents

logger = logging.getLogger(__name__)

ALLOWED_ASSISTANT_TOOLS = {
    "search_events",
    "get_incidents",
    "get_analytics_summary",
    "get_camera_status",
    "get_member_presence",
}

_FORBIDDEN_SQL_RE = re.compile(
    r"\b(select|insert|update|delete|drop|alter|truncate|grant|revoke|union|pg_sleep)\b",
    re.IGNORECASE,
)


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
    tools_used: List[str] = field(default_factory=list)
    cards: List[Dict[str, Any]] = field(default_factory=list)


def execute_readonly_tool(
    db: Session,
    tool_name: str,
    args: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[Path], List[str]]:
    """Execute a whitelisted read-only Python tool safely (zero SQL generation, trash excluded)."""
    clean_tool = (tool_name or "").strip()
    if clean_tool not in ALLOWED_ASSISTANT_TOOLS:
        raise ValueError(f"Tool '{clean_tool}' is not permitted (allowed: {sorted(ALLOWED_ASSISTANT_TOOLS)})")

    if args is not None and not isinstance(args, dict):
        raise ValueError("Tool arguments must be a JSON object")
    safe_args = args or {}

    # Guard against prompt-injected SQL strings passed as arguments
    if "sql" in safe_args or "query_sql" in safe_args:
        raise ValueError("Raw SQL arguments are strictly prohibited")
    for k, v in safe_args.items():
        if isinstance(v, str) and (";" in v or "--" in v) and _FORBIDDEN_SQL_RE.search(v):
            raise ValueError(f"Unsafe SQL pattern rejected in argument '{k}'")

    settings = get_settings()
    tz_name = settings.timezone
    now = datetime.now(timezone.utc)
    snap_paths: List[Path] = []
    snap_urls: List[str] = []

    if clean_tool == "search_events":
        hours = max(1, min(24 * 30, int(safe_args.get("hours") or 24)))
        limit = max(1, min(15, int(safe_args.get("limit") or 8)))
        cutoff = now - timedelta(hours=hours)

        q = (
            db.query(Event)
            .outerjoin(Camera, Event.camera_id == Camera.id)
            .options(joinedload(Event.camera))
            .filter(Event.deleted_at.is_(None), Event.created_at >= cutoff)
        )
        cam_id = str(safe_args.get("camera_id") or "").strip()
        if cam_id:
            q = q.filter(Event.camera_id == cam_id)
        lvl = str(safe_args.get("alert_level") or "").strip().upper()
        if lvl in {"GREEN", "YELLOW", "RED"}:
            q = q.filter(Event.alert_level == lvl)
        if bool(safe_args.get("fall_only")):
            q = q.filter(Event.fall_detected.is_(True))
        if safe_args.get("min_risk_score") is not None:
            try:
                min_rs = max(0, min(100, int(safe_args["min_risk_score"])))
                q = q.filter(Event.risk_score >= min_rs)
            except (TypeError, ValueError):
                pass
        btag = str(safe_args.get("behavior_tag") or "").strip().lower()
        if btag:
            q = q.filter(Event.behavior_tag == btag)
        kw = str(safe_args.get("keyword") or "").strip()[:64]
        if kw:
            like = f"%{kw}%"
            q = q.filter(
                or_(
                    Event.ai_description.ilike(like),
                    Event.notes.ilike(like),
                    Camera.name.ilike(like),
                    cast(Event.matched_faces_json, SAText).ilike(like),
                )
            )

        total_matched = q.count()
        rows = q.order_by(Event.created_at.desc(), Event.id.desc()).limit(limit).all()
        items = []
        for ev in rows:
            signed_u = ""
            if ev.annotated_image_path and Path(ev.annotated_image_path).is_file():
                signed_u = sign_media_url(to_storage_url(ev.annotated_image_path)) or ""
                if len(snap_paths) < 2:
                    snap_paths.append(Path(ev.annotated_image_path))
                    if signed_u:
                        snap_urls.append(signed_u)
            items.append(
                {
                    "id": ev.id,
                    "camera_id": ev.camera_id,
                    "camera_name": ev.camera.name if ev.camera else ev.camera_id,
                    "time_vn": _fmt_local(ev.created_at, tz_name),
                    "alert_level": ev.alert_level,
                    "person_count": ev.person_count,
                    "risk_score": ev.risk_score,
                    "behavior_tag": ev.behavior_tag,
                    "fall_detected": bool(ev.fall_detected),
                    "reid_matched_camera": ev.reid_matched_camera,
                    "reid_match_score": ev.reid_match_score,
                    "summary": (ev.ai_description or ev.notes or "")[:160],
                    "image_url": signed_u,
                }
            )
        return {"total_matched": total_matched, "hours": hours, "events": items}, snap_paths, snap_urls

    if clean_tool == "get_incidents":
        limit = max(1, min(10, int(safe_args.get("limit") or 6)))
        incs = list_incidents(db, limit=limit)
        out_incs = []
        for inc in incs:
            out_incs.append(
                {
                    "incident_id": inc.incident_id,
                    "started_vn": _fmt_local(inc.started_at, tz_name),
                    "ended_vn": _fmt_local(inc.ended_at, tz_name),
                    "max_alert_level": inc.max_alert_level.value,
                    "event_count": inc.event_count,
                    "has_fall": inc.has_fall,
                    "cameras": inc.cameras,
                    "steps": [
                        {
                            "event_id": s.event_id,
                            "camera_name": s.camera_name,
                            "time_vn": _fmt_local(s.created_at, tz_name),
                            "risk_score": s.risk_score,
                            "reid_matched_camera": s.reid_matched_camera,
                            "reid_match_score": s.reid_match_score,
                            "summary": (s.ai_description or s.notes)[:130],
                        }
                        for s in inc.journey[:6]
                    ],
                }
            )
            if inc.journey and len(snap_urls) < 2 and inc.journey[-1].annotated_image_url:
                snap_urls.append(inc.journey[-1].annotated_image_url)
        return {"incident_count": len(out_incs), "incidents": out_incs}, snap_paths, snap_urls

    if clean_tool == "get_analytics_summary":
        days = max(1, min(30, int(safe_args.get("days") or 7)))
        cutoff = now - timedelta(days=days)
        evs = (
            db.query(Event)
            .options(joinedload(Event.camera))
            .filter(Event.deleted_at.is_(None), Event.created_at >= cutoff)
            .all()
        )
        by_cam: Dict[str, int] = {}
        for e in evs:
            cname = e.camera.name if e.camera else e.camera_id
            by_cam[cname] = by_cam.get(cname, 0) + 1
        return (
            {
                "days": days,
                "total_events": len(evs),
                "red_count": sum(1 for e in evs if e.alert_level == "RED"),
                "yellow_count": sum(1 for e in evs if e.alert_level == "YELLOW"),
                "green_count": sum(1 for e in evs if e.alert_level == "GREEN"),
                "fall_count": sum(1 for e in evs if e.fall_detected),
                "high_risk_70_plus": sum(1 for e in evs if (e.risk_score or 0) >= 70),
                "false_positive_count": sum(1 for e in evs if e.is_false_positive),
                "events_by_camera": by_cam,
            },
            snap_paths,
            snap_urls,
        )

    if clean_tool == "get_camera_status":
        cam_id = str(safe_args.get("camera_id") or "").strip()
        q = db.query(Camera).order_by(Camera.sort_order.asc(), Camera.created_at.asc())
        if cam_id:
            q = q.filter(Camera.id == cam_id)
        cams = q.limit(20).all()
        state = db.query(SystemState).filter(SystemState.id == 1).first()
        return (
            {
                "house_mode": state.house_mode if state else "away",
                "cameras": [
                    {
                        "id": c.id,
                        "name": c.name,
                        "group": c.group_name,
                        "is_active": c.is_active,
                        "is_offline": c.is_offline,
                        "package_state": c.package_state,
                        "fall_detection_enabled": c.fall_detection_enabled,
                        "last_seen_vn": _fmt_local(c.last_seen_at, tz_name),
                        "skipped_static_frames": int(c.skipped_static_frames or 0),
                    }
                    for c in cams
                ],
            },
            snap_paths,
            snap_urls,
        )

    # get_member_presence
    members = db.query(MemberPresence).order_by(MemberPresence.updated_at.desc()).limit(20).all()
    return (
        {
            "members": [
                {
                    "member_key": m.member_key,
                    "member_name": m.display_name,
                    "is_home": bool(m.is_home),
                    "updated_vn": _fmt_local(m.updated_at, tz_name),
                }
                for m in members
            ]
        },
        snap_paths,
        snap_urls,
    )


class AssistantService:
    """Processes Vietnamese natural-language questions with Fast Router + Hybrid Tool-Calling."""

    def __init__(self) -> None:
        self._settings = get_settings()

    def _detect_mode_intent(self, norm_q: str) -> Optional[str]:
        q_s = norm_q.strip()
        if q_s == "/home":
            return "home"
        if q_s == "/away":
            return "away"
        if q_s == "/night":
            return "night"
        if q_s == "/guest":
            return "guest"
        if q_s == "/vacation":
            return "vacation"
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

    def _is_complex_analytical_query(self, norm_q: str) -> bool:
        analytical_markers = (
            "su co",
            "hanh trinh",
            "di chuyen",
            "lien tiep",
            "phan tich",
            "so sanh",
            "7 ngay",
            "tuan nay",
            "bao nham",
            "rui ro",
            "risk",
            "ai dang o nha",
            "thanh vien",
            "hien dien",
            "kien hang",
            "giao hang",
            "lang vang",
            "tai sao",
            "tong hop",
        )
        return any(m in norm_q for m in analytical_markers)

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
        elif "7 ngay" in norm_q or "tuan" in norm_q:
            start_local = local_now - timedelta(days=7)
            period_label = "7 ngày qua"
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
                tools_used=["search_events"],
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
            rs_txt = f" (Risk {ev.risk_score}/100)" if ev.risk_score is not None else ""
            lines.append(f"- [{ev.alert_level}]{rs_txt} {t_str} | {cam_name}: {desc}")

        latest_paths: List[Path] = []
        latest_urls: List[str] = []
        event_cards: List[Dict[str, Any]] = []
        for idx, ev in enumerate(events[:4]):
            cam_name = ev.camera.name if ev.camera else ev.camera_id
            signed_u = ""
            if ev.annotated_image_path and Path(ev.annotated_image_path).exists():
                signed_u = sign_media_url(to_storage_url(ev.annotated_image_path)) or ""
                if idx == 0:
                    latest_paths.append(Path(ev.annotated_image_path))
                    if signed_u:
                        latest_urls.append(signed_u)
            event_cards.append(
                {
                    "type": "event",
                    "event_id": ev.id,
                    "camera_id": ev.camera_id,
                    "camera_name": cam_name,
                    "alert_level": ev.alert_level,
                    "fall_detected": bool(ev.fall_detected),
                    "risk_score": ev.risk_score,
                    "time_vn": _fmt_local(ev.created_at, self._settings.timezone),
                    "summary": (ev.ai_description or ev.notes or f"{ev.person_count} người")[:160],
                    "thumbnail_url": signed_u,
                    "acknowledged": bool(ev.acknowledged),
                }
            )

        return AssistantReply(
            answer_vi="\n".join(lines),
            intent="event_history",
            snapshot_paths=latest_paths,
            snapshot_urls=latest_urls,
            tools_used=["search_events"],
            cards=event_cards,
        )

    def _handle_deterministic_analytical_fallback(
        self, db: Session, norm_q: str, matched_cams: List[Camera]
    ) -> AssistantReply:
        """Offline/mock deterministic tool-backed answer when LLM provider is mock or unavailable."""
        tools_used: List[str] = []
        parts: List[str] = []
        paths: List[Path] = []
        urls: List[str] = []

        if any(k in norm_q for k in ("su co", "hanh trinh", "di chuyen", "lien tiep")):
            res, p, u = execute_readonly_tool(db, "get_incidents", {"limit": 5})
            tools_used.append("get_incidents")
            paths.extend(p)
            urls.extend(u)
            incs = res["incidents"]
            if not incs:
                parts.append("Hiện chưa có chuỗi sự cố đa camera nào được ghi nhận.")
            else:
                parts.append(f"Ghi nhận {len(incs)} chuỗi sự cố gần nhất:")
                for inc in incs[:3]:
                    cams_str = " → ".join(inc["cameras"])
                    parts.append(
                        f"• [{inc['max_alert_level']}] {inc['started_vn']}: {cams_str} ({inc['event_count']} sự kiện)"
                    )

        if any(k in norm_q for k in ("thanh vien", "ai dang o nha", "hien dien")):
            res, _, _ = execute_readonly_tool(db, "get_member_presence", {})
            tools_used.append("get_member_presence")
            mems = res["members"]
            if not mems:
                parts.append("Chưa có dữ liệu webhook hiện diện thành viên nào.")
            else:
                home_names = [m["member_name"] for m in mems if m["is_home"]]
                away_names = [m["member_name"] for m in mems if not m["is_home"]]
                parts.append(
                    f"Hiện diện gia đình: Đang ở nhà ({', '.join(home_names) or 'không có'}) | "
                    f"Ngoài nhà ({', '.join(away_names) or 'không có'})."
                )

        if not parts or any(k in norm_q for k in ("7 ngay", "tuan", "phan tich", "tong hop", "bao nham", "rui ro")):
            days = 7 if ("7 ngay" in norm_q or "tuan" in norm_q) else 1
            res, _, _ = execute_readonly_tool(db, "get_analytics_summary", {"days": days})
            tools_used.append("get_analytics_summary")
            parts.append(
                f"Tổng hợp {days} ngày qua: {res['total_events']} sự kiện "
                f"(RED: {res['red_count']}, YELLOW: {res['yellow_count']}, GREEN: {res['green_count']}, "
                f"Risk>=70: {res['high_risk_70_plus']}, Té ngã: {res['fall_count']}, Báo nhầm: {res['false_positive_count']})."
            )
            if matched_cams:
                ev_res, p2, u2 = execute_readonly_tool(
                    db, "search_events", {"camera_id": matched_cams[0].id, "hours": days * 24, "limit": 4}
                )
                tools_used.append("search_events")
                paths.extend(p2)
                urls.extend(u2)
                for ev in ev_res["events"][:3]:
                    parts.append(f"- [{ev['alert_level']}] {ev['time_vn']} ({ev['camera_name']}): {ev['summary']}")

        return AssistantReply(
            answer_vi="\n".join(parts),
            intent="tool_analysis",
            snapshot_paths=paths[:2],
            snapshot_urls=urls[:2],
            tools_used=tools_used,
        )

    def _run_hybrid_tool_loop(
        self,
        db: Session,
        state: SystemState,
        question: str,
        cameras: List[Camera],
        history: List[Dict[str, str]],
    ) -> Optional[AssistantReply]:
        """Execute up to 2 JSON tool-calling turns with VisionLLMService.call_text_llm."""
        vision = get_vision_llm_service()
        cam_catalog = [{"id": c.id, "name": c.name, "location": c.location or ""} for c in cameras]
        tool_spec = (
            "Các tool chỉ-đọc được phép gọi:\n"
            "1. search_events: {\"camera_id\": str|null, \"alert_level\": \"RED\"|\"YELLOW\"|\"GREEN\"|null, \"hours\": 1..720, \"fall_only\": bool, \"min_risk_score\": 0..100|null, \"behavior_tag\": str|null, \"keyword\": str|null, \"limit\": 1..10}\n"
            "2. get_incidents: {\"limit\": 1..8}\n"
            "3. get_analytics_summary: {\"days\": 1..30}\n"
            "4. get_camera_status: {\"camera_id\": str|null}\n"
            "5. get_member_presence: {}\n"
        )
        observations: List[Dict[str, Any]] = []
        tools_used: List[str] = []
        collected_paths: List[Path] = []
        collected_urls: List[str] = []

        for _step in range(2):
            prompt = (
                "Bạn là Quản gia AI an ninh gia đình HomeGuard AI. Không bao giờ tự bịa dữ liệu hoặc viết SQL.\n"
                f"Danh sách camera hiện có: {json.dumps(cam_catalog, ensure_ascii=False)}\n"
                f"Lịch sử hội thoại gần nhất: {json.dumps(history[-6:], ensure_ascii=False)}\n"
                f"{tool_spec}"
                f"Kết quả tool đã chạy ở bước trước: {json.dumps(observations, ensure_ascii=False)}\n"
                f"Câu hỏi hiện tại của chủ nhà: {question}\n"
                "Nếu cần tra cứu thêm dữ liệu DB, trả về JSON: "
                "{\"action\": \"call_tool\", \"tool\": \"<tên_tool>\", \"args\": {...}}\n"
                "Nếu đã đủ dữ liệu để trả lời chính xác bằng tiếng Việt tự nhiên, ngắn gọn, trả về JSON: "
                "{\"action\": \"final_answer\", \"answer_vi\": \"<câu trả lời tiếng Việt rõ ràng>\"}"
            )
            try:
                raw_resp = vision.call_text_llm(db=db, state=state, prompt=prompt, json_mode=True)
            except Exception as exc:
                logger.warning("Assistant tool-calling LLM request failed: %s", exc)
                return None

            if not raw_resp:
                return None

            cleaned = VisionLLMService._strip_json_fences(raw_resp)
            try:
                parsed = json.loads(cleaned)
            except (ValueError, TypeError):
                return AssistantReply(
                    answer_vi=cleaned[:900],
                    intent="tool_analysis",
                    snapshot_paths=collected_paths[:2],
                    snapshot_urls=collected_urls[:2],
                    tools_used=tools_used,
                )

            action = str(parsed.get("action") or "").strip().lower()
            if action == "final_answer" or (not action and parsed.get("answer_vi")):
                ans = str(parsed.get("answer_vi") or "").strip()
                if not ans:
                    return None
                db.commit()
                return AssistantReply(
                    answer_vi=ans,
                    intent="tool_analysis",
                    snapshot_paths=collected_paths[:2],
                    snapshot_urls=collected_urls[:2],
                    tools_used=tools_used,
                )

            if action == "call_tool":
                t_name = str(parsed.get("tool") or "").strip()
                t_args = parsed.get("args") if isinstance(parsed.get("args"), dict) else {}
                try:
                    t_out, t_paths, t_urls = execute_readonly_tool(db, t_name, t_args)
                    tools_used.append(t_name)
                    for p in t_paths:
                        if p not in collected_paths:
                            collected_paths.append(p)
                    for u in t_urls:
                        if u and u not in collected_urls:
                            collected_urls.append(u)
                    observations.append({"tool": t_name, "result": t_out})
                except ValueError as exc:
                    observations.append({"tool": t_name, "error": str(exc)})
                continue

            break

        # Final synthesis after 2 tool calls
        if observations:
            synth_prompt = (
                "Dựa trên kết quả truy vấn an ninh sau đây, hãy tổng hợp câu trả lời tiếng Việt ngắn gọn, chính xác cho chủ nhà:\n"
                f"Câu hỏi: {question}\n"
                f"Dữ liệu: {json.dumps(observations, ensure_ascii=False)}\n"
                "Trả về JSON: {\"answer_vi\": \"...\"}"
            )
            try:
                final_raw = vision.call_text_llm(db=db, state=state, prompt=synth_prompt, json_mode=True)
                if final_raw:
                    obj = json.loads(VisionLLMService._strip_json_fences(final_raw))
                    ans = str(obj.get("answer_vi") or "").strip()
                    if ans:
                        db.commit()
                        return AssistantReply(
                            answer_vi=ans,
                            intent="tool_analysis",
                            snapshot_paths=collected_paths[:2],
                            snapshot_urls=collected_urls[:2],
                            tools_used=tools_used,
                        )
            except Exception as exc:
                logger.warning("Assistant final synthesis failed: %s", exc)

        return None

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
        session_key: str = "default",
        ui_profile: str = "admin",
    ) -> AssistantReply:
        """Route Vietnamese question across Fast Rule Router, Hybrid Tool-Calling & Short-Term Memory."""
        clean_q = re.sub(r"\s+", " ", question.strip())
        norm_q = _normalize_vi(clean_q)
        is_family = str(ui_profile or "admin").strip().lower() == "family"
        cache = get_hot_cache()
        history = cache.get_assistant_history(session_key)

        state = db.query(SystemState).filter(SystemState.id == 1).first()
        if state is None:
            state = SystemState(id=1, house_mode=self._settings.default_house_mode)
            db.add(state)
            db.flush()

        def _remember(rep: AssistantReply) -> AssistantReply:
            cache.append_assistant_turn(session_key, "user", clean_q)
            cache.append_assistant_turn(session_key, "assistant", rep.answer_vi)
            return rep

        # 1. Fast Security Mode Intent (NEVER silently disable security; require confirmation)
        target_mode = self._detect_mode_intent(norm_q)
        if target_mode is not None:
            mode_vi = {
                "home": "Ở NHÀ (tắt báo động)",
                "night": "NGỦ ĐÊM",
                "away": "VẮNG NHÀ",
                "guest": "CÓ KHÁCH",
                "vacation": "VẮNG DÀI NGÀY",
            }.get(target_mode, target_mode.upper())
            return _remember(
                AssistantReply(
                    answer_vi=(
                        f"Tôi hiểu bạn muốn chuyển chế độ nhà sang **{mode_vi}**. "
                        "Để đảm bảo an toàn, vui lòng bấm nút xác nhận bên dưới."
                    ),
                    intent="mode_control",
                    pending_action={"type": "set_mode", "target_mode": target_mode},
                )
            )

        # 1b. Quick Status & Camera Inspection Cards (/status or 'trang thai' or 'nha dang on khong')
        cameras = db.query(Camera).order_by(Camera.sort_order.asc(), Camera.created_at.asc()).all()
        if norm_q.strip() in {
            "/status",
            "trang thai",
            "tinh trang",
            "trang thai nha",
            "nha dang on khong?",
            "nha dang on khong",
        }:
            now_utc = datetime.now(timezone.utc)
            cam_cards: List[Dict[str, Any]] = []
            mode_vi_short = {
                "home": "Ở nhà",
                "away": "Ra ngoài",
                "night": "Ngủ đêm",
                "guest": "Có khách",
                "vacation": "Đi vắng dài",
            }.get(state.house_mode, state.house_mode.upper())
            online_cnt = sum(1 for c in cameras if c.is_active and not c.is_offline)
            summary_today, _, _ = execute_readonly_tool(db, "get_analytics_summary", {"days": 1})
            red_today = int(summary_today.get("red_count", 0))
            fall_today = int(summary_today.get("fall_count", 0))
            if is_family:
                if fall_today > 0:
                    headline = f"⚠️ Nhà đang có {fall_today} cảnh báo té ngã hôm nay — vui lòng kiểm tra ngay!"
                elif red_today > 0:
                    headline = f"Hôm nay có {red_today} việc cần kiểm tra (chế độ {mode_vi_short}, {online_cnt}/{len(cameras)} camera đang hoạt động)."
                else:
                    headline = f"Nhà cửa hiện đang yên ổn (chế độ {mode_vi_short}, {online_cnt}/{len(cameras)} camera hoạt động tốt)."
                lines = [headline]
            else:
                lines = [
                    f"Chế độ nhà: {state.house_mode.upper()} | Camera hoạt động: {online_cnt}/{len(cameras)} | Hôm nay: {summary_today.get('total_events', 0)} sự kiện ({red_today} RED)"
                ]
            for cam in cameras:
                sn_dt = cam.snoozed_until.replace(tzinfo=timezone.utc) if (cam.snoozed_until and cam.snoozed_until.tzinfo is None) else cam.snoozed_until
                mt_dt = cam.maintenance_until.replace(tzinfo=timezone.utc) if (cam.maintenance_until and cam.maintenance_until.tzinfo is None) else cam.maintenance_until
                is_snoozed = bool(sn_dt and now_utc < sn_dt)
                is_maint = bool(mt_dt and now_utc < mt_dt)
                snap_u = (
                    sign_media_url(to_storage_url(cam.last_snapshot_path)) or ""
                    if (cam.last_snapshot_path and Path(cam.last_snapshot_path).is_file())
                    else ""
                )
                status_lbl = (
                    ("Mất kết nối" if is_family else "OFFLINE")
                    if cam.is_offline
                    else ("Tạm tắt" if is_snoozed else ("Bảo trì" if is_maint else ("Đang tắt" if not cam.is_active else ("Đang hoạt động" if is_family else "Online"))))
                )
                lines.append(f"• {cam.name}: {status_lbl}")
                cam_cards.append(
                    {
                        "type": "camera",
                        "camera_id": cam.id,
                        "name": cam.name,
                        "is_active": bool(cam.is_active),
                        "is_offline": bool(cam.is_offline),
                        "is_snoozed": is_snoozed,
                        "is_maintenance": is_maint,
                        "last_seen_vn": _fmt_local(cam.last_seen_at, self._settings.timezone),
                        "thumbnail_url": snap_u,
                    }
                )
            return _remember(
                AssistantReply(
                    answer_vi="\n".join(lines),
                    intent="system_status",
                    tools_used=["get_camera_status", "get_analytics_summary"],
                    cards=cam_cards,
                )
            )

        # 1c. Quick Daily Digest (/digest or 'bao cao hom nay')
        if norm_q.strip() in {"/digest", "bao cao hom nay", "bao cao ngay", "tong ket ngay"}:
            from app.services.scheduler_service import build_daily_digest_text

            digest_txt = build_daily_digest_text(db)
            summary_res, _, _ = execute_readonly_tool(db, "get_analytics_summary", {"days": 1})
            return _remember(
                AssistantReply(
                    answer_vi=digest_txt,
                    intent="daily_digest",
                    tools_used=["get_analytics_summary"],
                    cards=[
                        {
                            "type": "digest",
                            "title": "Báo cáo nhanh hôm nay",
                            "total": summary_res.get("total_events", 0),
                            "red": summary_res.get("red_count", 0),
                            "yellow": summary_res.get("yellow_count", 0),
                            "green": summary_res.get("green_count", 0),
                            "fall": summary_res.get("fall_count", 0),
                        }
                    ],
                )
            )

        matched_cams = self._match_cameras(cameras, norm_q, explicit_camera_id)
        provider = (state.vision_provider or self._settings.vision_llm_provider).strip().lower()

        # 2. Live snapshot / visual inspection intent (prioritized when asking about right now on a camera)
        live_keywords = (
            "co ai",
            "gio sao",
            "hien tai",
            "luc nay",
            "xem anh",
            "chup",
            "kiem tra",
            "trong the nao",
        )
        is_analytical = self._is_complex_analytical_query(norm_q)
        if not is_analytical and any(kw in norm_q for kw in live_keywords):
            target_cams = matched_cams if matched_cams else [c for c in cameras if c.is_active]
            return _remember(self._handle_live_snapshot(db, state, clean_q, target_cams))

        # 3. Hybrid Tool-Calling for multi-condition / analytical queries (or follow-up questions using memory)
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
        if is_analytical or (provider != "mock" and (any(kw in norm_q for kw in history_keywords) or bool(history))):
            if provider != "mock":
                llm_reply = self._run_hybrid_tool_loop(db, state, clean_q, cameras, history)
                if llm_reply is not None:
                    return _remember(llm_reply)
            if is_analytical:
                return _remember(self._handle_deterministic_analytical_fallback(db, norm_q, matched_cams))

        # 4. Fast deterministic event count / history router
        if any(kw in norm_q for kw in history_keywords):
            return _remember(self._handle_event_history(db, norm_q, matched_cams))

        # 5. Camera mention without history keywords -> inspect latest snapshot
        if matched_cams:
            return _remember(self._handle_live_snapshot(db, state, clean_q, matched_cams))

        # 6. General help fallback
        active_cnt = sum(1 for c in cameras if c.is_active)
        return _remember(
            AssistantReply(
                answer_vi=(
                    f"Chế độ nhà hiện tại: {state.house_mode.upper()} | Camera đang bật: {active_cnt}/{len(cameras)}.\n"
                    "Bạn có thể hỏi tự nhiên hoặc điều tra nhiều điều kiện như:\n"
                    "• \"Cổng trước có ai không?\"\n"
                    "• \"Tổng hợp 7 ngày qua camera nào nhiều cảnh báo rủi ro cao nhất?\"\n"
                    "• \"Có chuỗi sự cố đa camera hay ai đang ở nhà không?\"\n"
                    "• \"Tui về nhà rồi\" (sẽ hỏi xác nhận đổi chế độ)"
                ),
                intent="general_help",
            )
        )


@lru_cache
def get_assistant_service() -> AssistantService:
    return AssistantService()
