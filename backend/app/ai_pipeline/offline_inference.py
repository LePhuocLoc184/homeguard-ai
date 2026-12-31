"""Smart Offline Inference Engine (Smart Rule + CV Heuristic Engine).

Used in two scenarios:
1. When `VISION_LLM_PROVIDER=mock` (offline / zero-cost smart operation).
2. As an automatic high-quality fallback whenever Gemini/OpenAI times out, hits HTTP 429/503,
   runs out of daily quota, or returns broken JSON.

Produces structured output aligned with Gemini Vision schema, including both concise technical
`summary_vi` and warm jargon-free `family_summary_vi` for elderly family members.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence
from zoneinfo import ZoneInfo

from app.ai_pipeline.interfaces import DetectionBox
from app.services.presence_service import format_duration_vi

_VEHICLE_LABELS = {"car", "motorcycle", "bicycle", "truck"}
_PET_LABELS = {"cat", "dog"}
_PARCEL_LABELS = {"backpack", "handbag", "suitcase"}


@dataclass
class SmartOfflineInferenceResult:
    severity: str  # GREEN | YELLOW | RED
    risk_score: int  # 0..100
    risk_hint: str  # low | medium | high
    behavior_tag: str
    summary_vi: str
    family_summary_vi: str
    scene_reasoning_vi: str
    recommended_action: str
    confidence: float
    tags: List[str] = field(default_factory=list)
    suspicious_flags: List[str] = field(default_factory=list)
    risk_breakdown: Dict[str, int] = field(default_factory=dict)
    fall_detected: bool = False
    fall_confidence: float = 0.0
    fall_reason_vi: Optional[str] = None
    is_likely_false_alarm: bool = False


def _time_period_vi(local_hour: int) -> str:
    if 5 <= local_hour < 11:
        return "buổi sáng"
    if 11 <= local_hour < 14:
        return "buổi trưa"
    if 14 <= local_hour < 18:
        return "buổi chiều"
    if 18 <= local_hour < 22:
        return "buổi tối"
    return "ban đêm"


def run_smart_offline_inference(
    *,
    camera_name: str,
    house_mode: str,
    now_utc: datetime,
    tz_name: str = "Asia/Ho_Chi_Minh",
    detections: Sequence[DetectionBox] = (),
    matched_faces: Sequence[Dict[str, Any]] = (),
    roi_zones_hit: Sequence[str] = (),
    zone_priority_override: Optional[str] = None,
    fall_detected: bool = False,
    pose_fall_score: Optional[float] = None,
    pose_label: Optional[str] = None,
    tamper_flags: Sequence[str] = (),
    tamper_reason_vi: str = "",
    package_detected: bool = False,
    package_missing_alert: bool = False,
    frame_quality: Optional[Dict[str, Any]] = None,
    burst_count: int = 1,
    transient_single_frame: bool = False,
    presence_state: str = "ACTIVE",
    presence_dwell_sec: float = 0.0,
    loitering_detected: bool = False,
    camera_false_alarm_rate: float = 0.0,
    crossed_in: int = 0,
    crossed_out: int = 0,
) -> SmartOfflineInferenceResult:
    """Deterministic, zero-token CV heuristic inference engine."""
    dt_utc = now_utc if now_utc.tzinfo else now_utc.replace(tzinfo=timezone.utc)
    local_dt = dt_utc.astimezone(ZoneInfo(tz_name))
    local_hour = local_dt.hour
    time_hhmm = local_dt.strftime("%H:%M")
    period_vi = _time_period_vi(local_hour)
    is_late_night = local_hour >= 22 or local_hour < 5

    person_dets = [d for d in detections if d.label == "person"]
    vehicle_dets = [d for d in detections if d.label in _VEHICLE_LABELS]
    pet_dets = [d for d in detections if d.label in _PET_LABELS]
    parcel_dets = [d for d in detections if d.label in _PARCEL_LABELS]

    person_count = len(person_dets)
    max_person_conf = max((float(d.confidence) for d in person_dets), default=0.0)

    known_green = [
        str(f.get("name"))
        for f in matched_faces
        if isinstance(f, dict) and f.get("name") and f.get("trust_level") == "GREEN"
    ]
    known_yellow = [
        str(f.get("name"))
        for f in matched_faces
        if isinstance(f, dict) and f.get("name") and f.get("trust_level") == "YELLOW"
    ]
    known_outside = [
        str(f.get("name"))
        for f in matched_faces
        if isinstance(f, dict) and f.get("name") and f.get("reason") == "outside_allowed_hours"
    ]
    has_spoof = any(
        isinstance(f, dict) and f.get("reason") == "possible_spoof" for f in matched_faces
    )
    has_unknown_person = person_count > (len(known_green) + len(known_yellow) + len(known_outside))

    fq = frame_quality or {}
    is_blurry = bool(fq.get("is_blurry", False))
    is_dark = bool(fq.get("is_dark", False))
    is_backlit = bool(fq.get("is_backlit", False))
    q_score = float(fq.get("quality_score", 75.0))

    breakdown: Dict[str, int] = {}
    tags: List[str] = []
    suspicious_flags: List[str] = []
    t_flags = list(tamper_flags or [])
    rois = [str(z) for z in roi_zones_hit if str(z).strip()]

    # --- Critical Priority 1: Fall Detected ---
    pose_score_f = float(pose_fall_score or 0.0)
    if fall_detected or pose_score_f >= 0.78:
        conf = max(0.82, min(0.98, pose_score_f if pose_score_f > 0 else 0.85))
        breakdown["fall_signal"] = 95
        tags.extend(["fall", "emergency"])
        reason = f"Phát hiện tư thế nằm ngã bất thường ({pose_label or 'horizontal'})"
        who = ", ".join(known_green) if known_green else "một người"
        return SmartOfflineInferenceResult(
            severity="RED",
            risk_score=95,
            risk_hint="high",
            behavior_tag="fall_suspected",
            summary_vi=f"Cảnh báo khẩn: phát hiện {who} có dấu hiệu bị ngã tại {camera_name} lúc {time_hhmm}.",
            family_summary_vi=f"Cảnh báo khẩn cấp: Có dấu hiệu {who} bị ngã ở {camera_name} lúc {time_hhmm}. Hãy kiểm tra ngay!",
            scene_reasoning_vi=f"{reason} (độ tin cậy {conf:.0%}, chế độ {house_mode}).",
            recommended_action="Kiểm tra camera hoặc gọi điện xác nhận an toàn ngay lập tức.",
            confidence=round(conf, 3),
            tags=tags,
            suspicious_flags=suspicious_flags,
            risk_breakdown=breakdown,
            fall_detected=True,
            fall_confidence=round(conf, 3),
            fall_reason_vi=reason,
            is_likely_false_alarm=False,
        )

    # --- Critical Priority 2: Camera Tamper ---
    if t_flags:
        score = 92 if is_late_night else 88
        breakdown["tamper"] = score
        tags.append("tamper")
        suspicious_flags.extend(t_flags)
        t_txt = tamper_reason_vi or "ống kính có dấu hiệu bị che, làm mờ hoặc xoay lệch góc"
        return SmartOfflineInferenceResult(
            severity="RED",
            risk_score=score,
            risk_hint="high",
            behavior_tag="tamper_alert",
            summary_vi=f"Cảnh báo phá hoại camera {camera_name}: {t_txt}.",
            family_summary_vi=f"Camera {camera_name} đang bị che hoặc xê dịch góc quay lúc {time_hhmm}. Hãy kiểm tra lại camera.",
            scene_reasoning_vi=f"Cờ tamper={','.join(t_flags)}, độ nét={fq.get('laplacian_var', '-')}.",
            recommended_action="Kiểm tra trực tiếp vị trí lắp đặt camera.",
            confidence=0.9,
            tags=tags,
            suspicious_flags=suspicious_flags,
            risk_breakdown=breakdown,
        )

    # --- Critical Priority 3: Package Missing ---
    if package_missing_alert:
        score = 90 if is_late_night else 84
        breakdown["package_missing"] = score
        tags.append("package_missing")
        suspicious_flags.append("package_missing")
        return SmartOfflineInferenceResult(
            severity="RED",
            risk_score=score,
            risk_hint="high",
            behavior_tag="package_event",
            summary_vi=f"Cảnh báo: kiện hàng trước {camera_name} đã biến mất nhưng không khớp người nhà lúc {time_hhmm}.",
            family_summary_vi=f"Kiện hàng đặt trước {camera_name} vừa bị lấy đi lúc {time_hhmm} mà không thấy người quen.",
            scene_reasoning_vi="Trạng thái kiện hàng chuyển từ present sang missing_alert không có mặt GREEN.",
            recommended_action="Mở ảnh gần nhất để xác nhận ai đã lấy kiện hàng.",
            confidence=0.84,
            tags=tags,
            suspicious_flags=suspicious_flags,
            risk_breakdown=breakdown,
        )

    # --- No person detected (Pets / Vehicles / Packages / Motion) ---
    if person_count <= 0:
        if package_detected or parcel_dets:
            tags.append("package")
            return SmartOfflineInferenceResult(
                severity="GREEN",
                risk_score=28,
                risk_hint="low",
                behavior_tag="package_event",
                summary_vi=f"Ghi nhận kiện hàng/túi đồ xuất hiện tại {camera_name} lúc {time_hhmm}.",
                family_summary_vi=f"Có kiện hàng hoặc túi đồ mới đặt trước {camera_name} lúc {time_hhmm}.",
                scene_reasoning_vi="Không có người, phát hiện vật thể dạng kiện hàng/túi.",
                recommended_action="Kiểm tra nhận hàng khi thuận tiện.",
                confidence=0.72,
                tags=tags,
                risk_breakdown={"package": 28},
            )
        if pet_dets and not vehicle_dets:
            tags.append("pet")
            return SmartOfflineInferenceResult(
                severity="GREEN",
                risk_score=8,
                risk_hint="low",
                behavior_tag="possible_false_positive",
                summary_vi=f"Chỉ ghi nhận thú cưng di chuyển tại {camera_name} lúc {time_hhmm} (an toàn).",
                family_summary_vi=f"Chỉ có thú cưng chạy qua {camera_name} lúc {time_hhmm}, không có gì đáng lo.",
                scene_reasoning_vi="Chỉ phát hiện lớp thú cưng, không có người.",
                recommended_action="Không cần thao tác.",
                confidence=0.8,
                tags=tags,
                risk_breakdown={"pet": 8},
                is_likely_false_alarm=True,
            )
        if vehicle_dets:
            tags.append("vehicle")
            v_score = 22 if zone_priority_override is None else 45
            return SmartOfflineInferenceResult(
                severity="YELLOW" if v_score >= 40 and house_mode in {"away", "night", "vacation"} else "GREEN",
                risk_score=v_score,
                risk_hint="medium" if v_score >= 40 else "low",
                behavior_tag="vehicle_arrival",
                summary_vi=f"Phát hiện phương tiện đi qua/dừng trước {camera_name} lúc {time_hhmm}.",
                family_summary_vi=f"Có xe đi qua khu vực {camera_name} lúc {time_hhmm}.",
                scene_reasoning_vi=f"Phát hiện {len(vehicle_dets)} phương tiện, không có người.",
                recommended_action="Theo dõi thêm nếu xe dừng lâu.",
                confidence=0.75,
                tags=tags,
                risk_breakdown={"vehicle": v_score},
            )
        return SmartOfflineInferenceResult(
            severity="GREEN",
            risk_score=6,
            risk_hint="low",
            behavior_tag="normal_activity",
            summary_vi=f"Ghi nhận thay đổi ánh sáng/chuyển động nhẹ tại {camera_name} lúc {time_hhmm}, không có người.",
            family_summary_vi=f"Khu vực {camera_name} đang yên ắng, không có người.",
            scene_reasoning_vi="Không phát hiện người hoặc đối tượng nguy hiểm.",
            recommended_action="Không cần thao tác.",
            confidence=0.7,
            tags=["no_person"],
            risk_breakdown={"base": 6},
            is_likely_false_alarm=True,
        )

    # --- Person Detected: compute multi-factor Risk Score ---
    score = 0
    if known_green and not has_unknown_person and zone_priority_override != "RED":
        # Known family member
        who = ", ".join(known_green)
        tags.append("known_family")
        dur_txt = format_duration_vi(presence_dwell_sec)
        if presence_dwell_sec >= 25:
            fam_msg = f"{who} đang sinh hoạt ở {camera_name} (liên tục {dur_txt})."
            tech_msg = f"{who} (người nhà) đang sinh hoạt tại {camera_name} — phiên liên tục {dur_txt}."
        else:
            fam_msg = f"Có {who} ở {camera_name} lúc {time_hhmm} ({period_vi})."
            tech_msg = f"Nhận diện người nhà {who} tại {camera_name} lúc {time_hhmm}."
        return SmartOfflineInferenceResult(
            severity="GREEN",
            risk_score=10,
            risk_hint="low",
            behavior_tag="family_activity",
            summary_vi=tech_msg,
            family_summary_vi=fam_msg,
            scene_reasoning_vi=f"Khớp khuôn mặt GREEN ({who}), chế độ {house_mode}.",
            recommended_action="Không cần thao tác.",
            confidence=round(max(0.75, max_person_conf), 3),
            tags=tags,
            risk_breakdown={"known_family": 10},
        )

    # Home mode with no forbidden ROI hit
    if house_mode == "home" and zone_priority_override is None and not has_spoof:
        tags.append("home_mode")
        dur_txt = format_duration_vi(presence_dwell_sec)
        who = ", ".join(known_green + known_yellow) if (known_green or known_yellow) else f"{person_count} người"
        if presence_dwell_sec >= 25:
            fam_msg = f"{who} đang sinh hoạt bình thường ở {camera_name} (khoảng {dur_txt})."
        else:
            fam_msg = f"Có {who} đang ở {camera_name} lúc {time_hhmm} (nhà đang ở chế độ Ở nhà)."
        return SmartOfflineInferenceResult(
            severity="GREEN",
            risk_score=14,
            risk_hint="low",
            behavior_tag="family_activity",
            summary_vi=f"Ghi nhận {who} tại {camera_name} trong chế độ Ở nhà ({dur_txt if presence_dwell_sec >= 25 else time_hhmm}).",
            family_summary_vi=fam_msg,
            scene_reasoning_vi="Chế độ Ở nhà không có vi phạm vùng cấm hay té ngã.",
            recommended_action="Không cần thao tác.",
            confidence=round(max(0.65, max_person_conf), 3),
            tags=tags,
            risk_breakdown={"home_base": 14},
        )

    # Security / Warning evaluation
    base_mode_pts = {"home": 32, "guest": 40, "night": 60, "away": 62, "vacation": 70}.get(house_mode, 58)
    score += base_mode_pts
    breakdown["mode_base"] = base_mode_pts

    if is_late_night:
        score += 12
        breakdown["late_night"] = 12
        tags.append("late_night")

    if zone_priority_override == "RED":
        score = max(score + 18, 82)
        breakdown["forbidden_roi"] = 18
        tags.append("forbidden_roi")
    elif zone_priority_override == "YELLOW":
        score += 8
        breakdown["warning_roi"] = 8
        tags.append("warning_roi")

    if loitering_detected or (house_mode in {"away", "night", "vacation"} and presence_dwell_sec >= 60):
        score += 14
        breakdown["loitering"] = 14
        tags.append("loitering")
        suspicious_flags.append("loitering_near_entry")

    if known_outside:
        score += 14
        breakdown["outside_hours"] = 14
        tags.append("outside_allowed_hours")

    if has_spoof:
        score += 16
        breakdown["spoof_suspect"] = 16
        tags.append("possible_spoof")

    if crossed_in > 0:
        score += 8
        breakdown["tripwire_in"] = 8
    elif crossed_out > 0 and zone_priority_override != "RED":
        score -= 10
        breakdown["tripwire_out"] = -10

    # Temporal burst consistency: multi-frame boosts confidence, 1-frame flicker dampens false red
    if burst_count >= 2 and not transient_single_frame:
        score += 6
        breakdown["burst_confirmed"] = 6
        tags.append("temporal_confirmed")
    elif transient_single_frame and zone_priority_override != "RED":
        score -= 28
        breakdown["transient_flicker"] = -28
        tags.append("single_frame_flicker")

    # Frame quality penalty: avoid false RED on severely blurry/dark borderline frames
    quality_penalty = 0
    if is_blurry and max_person_conf < 0.72 and zone_priority_override != "RED":
        quality_penalty += 16
        tags.append("blurry_frame")
    if is_dark and max_person_conf < 0.65 and zone_priority_override != "RED":
        quality_penalty += 10
        tags.append("dark_frame")
    if quality_penalty:
        score -= quality_penalty
        breakdown["low_quality_penalty"] = -quality_penalty

    # Adaptive false-alarm rate dampening on high-FP cameras (never suppresses forbidden ROI / loitering)
    if camera_false_alarm_rate >= 0.45 and zone_priority_override != "RED" and not loitering_detected:
        fp_pen = int(round(min(18.0, camera_false_alarm_rate * 22.0)))
        score -= fp_pen
        breakdown["camera_fp_history"] = -fp_pen

    score = max(5, min(100, int(round(score))))
    is_fp_likely = bool(
        (transient_single_frame and score < 40)
        or (is_blurry and is_dark and max_person_conf < 0.55 and zone_priority_override != "RED")
    )

    if score >= 70:
        severity = "RED"
        risk_hint = "high"
    elif score >= 40:
        severity = "YELLOW"
        risk_hint = "medium"
    else:
        severity = "GREEN"
        risk_hint = "low"

    # Behavior tag
    if zone_priority_override == "RED":
        btag = "intrusion_forbidden"
    elif loitering_detected or (house_mode in {"away", "night", "vacation"} and presence_dwell_sec >= 60):
        btag = "loitering"
    elif is_fp_likely:
        btag = "possible_false_positive"
    elif known_yellow and not has_unknown_person:
        btag = "delivery"
    elif crossed_out > 0 and crossed_in == 0:
        btag = "passerby"
    else:
        btag = "general_alert"

    # Natural Vietnamese descriptions (Admin + Senior-Friendly Family)
    roi_phrase = f" vào khu vực {', '.join(rois)}" if rois else ""
    dur_phrase = f" (ở lại khoảng {format_duration_vi(presence_dwell_sec)})" if presence_dwell_sec >= 30 else ""
    if known_outside:
        who_vi = f"{', '.join(known_outside)} (ngoài khung giờ cho phép)"
    elif known_yellow and not has_unknown_person:
        who_vi = f"{', '.join(known_yellow)}"
    elif person_count == 1:
        who_vi = "1 người lạ" if severity == "RED" else "1 người chưa rõ mặt"
    else:
        who_vi = f"{person_count} người"

    if severity == "RED":
        if btag == "loitering":
            fam_msg = f"Cần kiểm tra: Có {who_vi} đứng lảng vảng gần {camera_name}{dur_phrase} lúc {time_hhmm}."
            tech_msg = f"Cảnh báo lảng vảng: {who_vi} di chuyển lặp lại tại {camera_name}{roi_phrase}{dur_phrase}."
            action = "Mở xem ảnh chi tiết và kiểm tra khu vực ngay."
        elif btag == "intrusion_forbidden":
            fam_msg = f"Cần kiểm tra: Có {who_vi} đi vào khu vực hạn chế ở {camera_name} lúc {time_hhmm}."
            tech_msg = f"Xâm nhập vùng cấm{roi_phrase}: phát hiện {who_vi} tại {camera_name} ({period_vi}, chế độ {house_mode})."
            action = "Kiểm tra ảnh ngay; kích hoạt SOS nếu phát hiện xâm nhập thật."
        else:
            fam_msg = f"Cần kiểm tra: Có {who_vi} xuất hiện ở {camera_name} lúc {time_hhmm} ({period_vi})."
            tech_msg = f"Phát hiện {who_vi} tại {camera_name}{roi_phrase}{dur_phrase} trong chế độ {house_mode}."
            action = "Kiểm tra ảnh và xác nhận đã xem hoặc báo nhầm."
    elif severity == "YELLOW":
        fam_msg = f"Chú ý: Có {who_vi} ghé qua {camera_name} lúc {time_hhmm}{dur_phrase}."
        tech_msg = f"Chú ý: ghi nhận {who_vi} tại {camera_name}{roi_phrase}{dur_phrase} lúc {time_hhmm}."
        action = "Xem nhanh ảnh khi tiện để xác nhận."
    else:
        if is_fp_likely:
            fam_msg = f"Hình ảnh ở {camera_name} lúc {time_hhmm} hơi mờ/tối nên có thể là báo nhầm."
            tech_msg = f"Tín hiệu yếu tại {camera_name} (ảnh mờ/nhiễu 1 khung hình), nhiều khả năng báo nhầm."
        else:
            fam_msg = f"Có {who_vi} đi ngang {camera_name} lúc {time_hhmm}."
            tech_msg = f"Ghi nhận {who_vi} tại {camera_name} lúc {time_hhmm}."
        action = "Không cần thao tác."

    quality_note = (
        f"chất lượng ảnh {q_score:.0f}/100 ({fq.get('lighting_label', 'day_clear')})"
        + (", hơi mờ" if is_blurry else "")
        + (", ngược sáng" if is_backlit else "")
    )
    reasoning = (
        f"Điểm rủi ro {score}/100 (chế độ {house_mode}, {period_vi}, {quality_note}, "
        f"chuỗi {burst_count} khung)."
    )
    eff_conf = max(0.35, min(0.96, (max_person_conf * 0.75 + (q_score / 100.0) * 0.25) - (0.18 if transient_single_frame else 0.0)))

    return SmartOfflineInferenceResult(
        severity=severity,
        risk_score=score,
        risk_hint=risk_hint,
        behavior_tag=btag,
        summary_vi=tech_msg,
        family_summary_vi=fam_msg,
        scene_reasoning_vi=reasoning,
        recommended_action=action,
        confidence=round(eff_conf, 3),
        tags=tags,
        suspicious_flags=suspicious_flags,
        risk_breakdown=breakdown,
        is_likely_false_alarm=is_fp_likely,
    )
