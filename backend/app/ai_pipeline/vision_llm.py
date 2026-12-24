"""Phase 3-5: Lightweight Vision LLM client with Multi-Frame Burst stitching & Vehicle Plate Hint."""

import base64
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

import cv2
import httpx
import numpy as np
from sqlalchemy.orm import Session

from app.ai_pipeline.interfaces import DetectionBox, PipelineContext, PipelineStage
from app.config import get_settings
from app.models import Camera, SystemState

logger = logging.getLogger(__name__)

ALLOWED_SUSPICIOUS_FLAGS = {
    "face_concealed",
    "dark_full_coverage",
    "carrying_object",
    "loitering_near_entry",
}


@dataclass
class VisionEventAnalysis:
    """Structured analysis returned by Vision LLM for a single or multi-frame event."""

    summary_vi: str
    risk_hint: str = "medium"
    suspicious_flags: List[str] = field(default_factory=list)
    fall_detected: bool = False
    fall_confidence: float = 0.0
    fall_reason_vi: Optional[str] = None
    vehicle_info_vi: Optional[str] = None
    plate_hint: Optional[str] = None
    provider: str = "mock"
    model: str = "mock"
    latency_ms: int = 0


class VisionLLMStage(PipelineStage):
    name = "vision_llm"

    def process(
        self,
        context: PipelineContext,
        detections: List[DetectionBox],
        image: np.ndarray,
    ) -> Tuple[List[DetectionBox], List[str]]:
        return detections, []


def stitch_burst_frames(image_paths: Sequence[Path]) -> Optional[np.ndarray]:
    """Stitch 2 representative burst frames side-by-side so Vision LLM can judge motion/fall."""
    valid_imgs = []
    for idx, p in enumerate(image_paths[:2]):
        img = cv2.imread(str(p))
        if img is not None and img.size > 0:
            banner = img.copy()
            cv2.rectangle(banner, (0, 0), (165, 28), (11, 15, 23), -1)
            cv2.putText(
                banner,
                f"KHUNG {idx + 1}",
                (8, 20),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.58,
                (0, 210, 255),
                2,
                cv2.LINE_AA,
            )
            valid_imgs.append(banner)

    if not valid_imgs:
        return None
    if len(valid_imgs) == 1:
        return valid_imgs[0]

    target_h = min(valid_imgs[0].shape[0], valid_imgs[1].shape[0], 540)
    resized = []
    for im in valid_imgs:
        h, w = im.shape[:2]
        new_w = max(1, int(round(w * (target_h / float(h)))))
        resized.append(cv2.resize(im, (new_w, target_h), interpolation=cv2.INTER_AREA))
    divider = np.full((target_h, 4, 3), (0, 180, 255), dtype=np.uint8)
    return np.hstack([resized[0], divider, resized[1]])


class VisionLLMService:
    """Provider-agnostic Vision LLM client using httpx with strict quota & safety guards."""

    def __init__(self) -> None:
        self._settings = get_settings()

    def _resolve_api_key(self, state: Optional[SystemState]) -> str:
        if state and state.vision_api_key_enc:
            from app.services.crypto_service import decrypt_secret

            dec = decrypt_secret(state.vision_api_key_enc)
            if dec.strip():
                return dec.strip()
        return self._settings.vision_llm_api_key.strip()

    def _encode_array_b64(self, img: np.ndarray) -> str:
        h, w = img.shape[:2]
        max_side = max(self._settings.vision_max_image_side, 256)
        if max(h, w) > max_side:
            scale = max_side / float(max(h, w))
            img = cv2.resize(
                img,
                (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                interpolation=cv2.INTER_AREA,
            )
        quality = min(95, max(30, self._settings.vision_jpeg_quality))
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not ok:
            raise RuntimeError("Failed to JPEG-encode image for Vision LLM")
        return base64.b64encode(buf.tobytes()).decode("ascii")

    def _compress_image_b64(self, image_path: Path) -> str:
        img = cv2.imread(str(image_path))
        if img is None or img.size == 0:
            raise ValueError(f"Cannot read image for Vision LLM: {image_path}")
        return self._encode_array_b64(img)

    def _consume_daily_quota(self, db: Session, state: SystemState) -> bool:
        today_str = (
            datetime.now(timezone.utc)
            .astimezone(ZoneInfo(self._settings.timezone))
            .strftime("%Y-%m-%d")
        )
        if state.vision_daily_date != today_str:
            state.vision_daily_date = today_str
            state.vision_daily_calls = 0

        if state.vision_daily_calls >= self._settings.vision_llm_max_daily_calls:
            logger.warning(
                "Vision LLM daily quota reached (%d/%d). Skipping call.",
                state.vision_daily_calls,
                self._settings.vision_llm_max_daily_calls,
            )
            return False

        state.vision_daily_calls += 1
        db.add(state)
        return True

    def _call_provider(
        self,
        api_key: str,
        provider: str,
        model: str,
        prompt: str,
        img_b64: str,
        json_mode: bool = True,
    ) -> str:
        if not api_key:
            raise RuntimeError("VISION_LLM_API_KEY is not configured")

        timeout = max(3, self._settings.vision_llm_timeout_seconds)

        if provider == "gemini":
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent"
            )
            body: Dict[str, Any] = {
                "contents": [
                    {
                        "parts": [
                            {"text": prompt},
                            {"inline_data": {"mime_type": "image/jpeg", "data": img_b64}},
                        ]
                    }
                ],
                "generationConfig": {"temperature": 0.2},
            }
            if json_mode:
                body["generationConfig"]["responseMimeType"] = "application/json"

            with httpx.Client(timeout=timeout) as client:
                resp = client.post(
                    url,
                    headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                    json=body,
                )
            if resp.status_code >= 400:
                raise RuntimeError(f"Gemini HTTP {resp.status_code}")
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise RuntimeError("Gemini returned empty candidates")
            parts = candidates[0].get("content", {}).get("parts", [])
            return "".join(p.get("text", "") for p in parts).strip()

        if provider == "openai_compatible":
            from app.services.security_utils import validate_outbound_url

            base_url = self._settings.vision_llm_base_url.rstrip("/")
            validate_outbound_url(
                base_url, allow_local_http=self._settings.allow_local_llm_http
            )
            url = f"{base_url}/chat/completions"
            body = {
                "model": model,
                "temperature": 0.2,
                "max_tokens": 420,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"},
                            },
                        ],
                    }
                ],
            }
            if json_mode:
                body["response_format"] = {"type": "json_object"}

            with httpx.Client(timeout=timeout) as client:
                resp = client.post(
                    url,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
            if resp.status_code >= 400:
                raise RuntimeError(f"OpenAI-compatible HTTP {resp.status_code}")
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise RuntimeError("OpenAI-compatible returned empty choices")
            return (choices[0].get("message", {}).get("content") or "").strip()

        raise ValueError(f"Unsupported VISION_LLM_PROVIDER: {provider}")

    @staticmethod
    def _strip_json_fences(raw_text: str) -> str:
        text = raw_text.strip()
        if "```" in text:
            # Handle markdown fences even when model adds short text before/after ```json ... ```
            first_fence = text.find("```")
            last_fence = text.rfind("```")
            if last_fence > first_fence:
                inner = text[first_fence + 3 : last_fence].strip()
                if inner.lower().startswith("json"):
                    inner = inner[4:].strip()
                if inner.startswith("{"):
                    return inner
        # Fallback: extract outermost JSON object {...}
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            return text[start : end + 1].strip()
        return text

    def _parse_event_response(
        self,
        raw_text: str,
        fall_enabled: bool,
        provider: str,
        model: str,
        latency_ms: int,
        house_mode: str = "away",
    ) -> VisionEventAnalysis:
        cleaned = self._strip_json_fences(raw_text)
        try:
            obj = json.loads(cleaned)
            summary = str(obj.get("summary_vi") or "").strip() or "Phát hiện hoạt động trong khung hình."
            risk = str(obj.get("risk_hint") or "medium").lower()
            if risk not in {"low", "medium", "high"}:
                risk = "medium"

            raw_flags = obj.get("suspicious_flags") or []
            flags: List[str] = []
            if isinstance(raw_flags, list):
                for f in raw_flags:
                    f_str = str(f).strip()
                    if f_str in ALLOWED_SUSPICIOUS_FLAGS and f_str not in flags:
                        flags.append(f_str)

            if house_mode in {"away", "night"} and "face_concealed" in flags:
                risk = "high"

            fall_det = bool(obj.get("fall_detected", False)) if fall_enabled else False
            try:
                fall_conf = float(obj.get("fall_confidence") or 0.0)
            except (TypeError, ValueError):
                fall_conf = 0.0
            fall_conf = max(0.0, min(1.0, fall_conf))
            fall_reason = obj.get("fall_reason_vi")

            veh_info = obj.get("vehicle_info_vi")
            plate = obj.get("plate_hint")
            if plate:
                plate = f"{str(plate).strip()[:32]} (AI gợi ý, cần đối chiếu ảnh gốc)"

            return VisionEventAnalysis(
                summary_vi=summary,
                risk_hint=risk,
                suspicious_flags=flags,
                fall_detected=fall_det,
                fall_confidence=fall_conf if fall_det else 0.0,
                fall_reason_vi=str(fall_reason).strip() if (fall_det and fall_reason) else None,
                vehicle_info_vi=str(veh_info).strip() if veh_info else None,
                plate_hint=plate,
                provider=provider,
                model=model,
                latency_ms=latency_ms,
            )
        except (ValueError, TypeError):
            return VisionEventAnalysis(
                summary_vi=cleaned[:300] or "Đã phân tích ảnh nhưng không đọc được JSON.",
                risk_hint="medium",
                provider=provider,
                model=model,
                latency_ms=latency_ms,
            )

    def _build_event_prompt(
        self,
        camera_name: str,
        house_mode: str,
        person_count: int,
        fall_enabled: bool,
        is_multiframe: bool = False,
        include_vehicle_hint: bool = False,
    ) -> str:
        multi_note = (
            "Ảnh gồm KHUNG 1 và KHUNG 2 liên tiếp nhau: hãy so sánh tư thế & vị trí giữa 2 khung để "
            "phân biệt người đang đi/cúi nhặt đồ với té ngã thật sự hoặc lảng vảng sát cửa.\n"
            if is_multiframe
            else ""
        )
        fall_instruction = (
            "Kiểm tra kỹ tư thế té ngã (F10): nếu thấy rõ người đang nằm ngã, ngã quỵ, nằm sấp hoặc "
            "nằm bất thường dưới sàn/bên cầu thang -> BẮT BUỘC đặt fall_detected=true, chấm fall_confidence "
            "từ 0.85 đến 0.98 và ghi fall_reason_vi ngắn gọn. KHÔNG đánh dấu té ngã nếu người đang ngồi ghế, "
            "ngồi sofa hoặc chỉ hơi cúi nhẹ."
            if fall_enabled
            else "Đặt fall_detected=false, fall_confidence=0.0, fall_reason_vi=null."
        )
        veh_instruction = (
            "Nếu thấy xe hơi/xe máy, mô tả ngắn gọn vào vehicle_info_vi và đọc biển số nhìn thấy rõ vào plate_hint (null nếu mờ)."
            if include_vehicle_hint
            else "Đặt vehicle_info_vi=null, plate_hint=null."
        )
        return (
            "Bạn là trợ lý an ninh gia đình HomeGuard AI. Hãy quan sát ảnh camera và trả về DUY NHẤT "
            "một JSON hợp lệ. Chỉ mô tả sự thật nhìn thấy, không bịa đặt danh tính.\n"
            f"Ngữ cảnh: Camera='{camera_name}', chế độ='{house_mode}', YOLO đếm được {person_count} người.\n"
            f"{multi_note}"
            "Cờ `suspicious_flags` (chỉ chọn nếu thấy rõ): "
            "\"face_concealed\", \"dark_full_coverage\", \"carrying_object\", \"loitering_near_entry\".\n"
            f"{fall_instruction}\n{veh_instruction}\n"
            "Schema JSON:\n"
            '{"summary_vi": "1-2 câu tiếng Việt súc tích", '
            '"risk_hint": "low|medium|high", '
            '"suspicious_flags": [], '
            '"fall_detected": false, '
            '"fall_confidence": 0.0, '
            '"fall_reason_vi": null, '
            '"vehicle_info_vi": null, '
            '"plate_hint": null}'
        )

    def analyze_event_snapshot(
        self,
        db: Session,
        state: SystemState,
        camera: Camera,
        image_path: Path,
        person_count: int,
        house_mode: str,
        now: datetime,
        extra_frame_paths: Optional[Sequence[Path]] = None,
        has_vehicle: bool = False,
        bypass_cooldown: bool = False,
    ) -> Optional[VisionEventAnalysis]:
        provider = (state.vision_provider or self._settings.vision_llm_provider).strip().lower()
        model = (state.vision_model or self._settings.vision_llm_model).strip()
        api_key = self._resolve_api_key(state)

        if not bypass_cooldown and camera.last_vision_call_at is not None:
            last_call = camera.last_vision_call_at
            if last_call.tzinfo is None:
                last_call = last_call.replace(tzinfo=timezone.utc)
            if (now - last_call).total_seconds() < self._settings.vision_llm_cooldown_seconds:
                return None

        if provider != "mock" and not api_key:
            logger.warning(
                "VISION_LLM_PROVIDER=%s but API key is empty; falling back to YOLO/Face alert.",
                provider,
            )
            return None

        if not self._consume_daily_quota(db, state):
            return None

        is_multiframe = bool(extra_frame_paths and len(extra_frame_paths) >= 2)
        include_veh = bool(has_vehicle and state.vehicle_plate_hint_enabled)

        start_ts = time.perf_counter()
        if provider == "mock":
            mf_tag = " (Multi-Frame Burst)" if is_multiframe else ""
            veh_info = "Phát hiện phương tiện trong khung hình." if include_veh else None
            plate = "59A-123.45 (AI gợi ý, cần đối chiếu ảnh gốc)" if include_veh else None
            latency_ms = int((time.perf_counter() - start_ts) * 1000)
            camera.last_vision_call_at = now
            return VisionEventAnalysis(
                summary_vi=(
                    f"[MOCK{mf_tag}] Ghi nhận {person_count} người tại '{camera.name}' "
                    f"trong chế độ {house_mode}."
                ),
                risk_hint="high" if house_mode == "away" else "medium",
                vehicle_info_vi=veh_info,
                plate_hint=plate,
                provider="mock",
                model=model or "mock-vision",
                latency_ms=latency_ms,
            )

        try:
            if is_multiframe and extra_frame_paths:
                stitched = stitch_burst_frames(extra_frame_paths)
                img_b64 = (
                    self._encode_array_b64(stitched)
                    if stitched is not None
                    else self._compress_image_b64(image_path)
                )
            else:
                img_b64 = self._compress_image_b64(image_path)

            prompt = self._build_event_prompt(
                camera_name=camera.name,
                house_mode=house_mode,
                person_count=person_count,
                fall_enabled=camera.fall_detection_enabled,
                is_multiframe=is_multiframe,
                include_vehicle_hint=include_veh,
            )
            raw_text = self._call_provider(
                api_key=api_key,
                provider=provider,
                model=model,
                prompt=prompt,
                img_b64=img_b64,
                json_mode=True,
            )
            latency_ms = int((time.perf_counter() - start_ts) * 1000)
            camera.last_vision_call_at = now
            return self._parse_event_response(
                raw_text=raw_text,
                fall_enabled=camera.fall_detection_enabled,
                provider=provider,
                model=model,
                latency_ms=latency_ms,
                house_mode=house_mode,
            )
        except Exception as exc:
            logger.warning(
                "Vision LLM (%s) failed for camera=%s: %s. Continuing without LLM description.",
                provider,
                camera.id,
                exc,
            )
            return None

    def answer_image_question(
        self,
        db: Session,
        state: SystemState,
        image_path: Path,
        question: str,
        camera_name: str,
        captured_at_local: str,
    ) -> str:
        provider = (state.vision_provider or self._settings.vision_llm_provider).strip().lower()
        model = (state.vision_model or self._settings.vision_llm_model).strip()
        api_key = self._resolve_api_key(state)

        if provider != "mock" and not api_key:
            return (
                f"Ảnh gần nhất của '{camera_name}' lúc {captured_at_local} đã sẵn sàng, "
                "nhưng chưa cấu hình VISION_LLM_API_KEY nên chưa thể phân tích nội dung ảnh."
            )

        if not self._consume_daily_quota(db, state):
            return (
                f"Đã hết hạn mức Vision LLM trong ngày ({self._settings.vision_llm_max_daily_calls} lượt). "
                f"Gửi kèm ảnh gần nhất của '{camera_name}' lúc {captured_at_local}."
            )

        if provider == "mock":
            return (
                f"[MOCK] Quan sát ảnh gần nhất từ '{camera_name}' (chụp lúc {captured_at_local}): "
                f"Tôi đã nhận câu hỏi \"{question}\". Hệ thống đang ở chế độ mô phỏng nên chưa gọi API thật."
            )

        prompt = (
            "Bạn là Quản gia AI của hệ thống an ninh HomeGuard AI. Hãy trả lời câu hỏi của chủ nhà "
            "bằng tiếng Việt tự nhiên, ngắn gọn (2-3 câu), chỉ dựa vào những gì nhìn thấy thật trong ảnh, "
            "không bịa đặt danh tính.\n"
            f"Camera: {camera_name} | Thời gian chụp: {captured_at_local}\n"
            f"Câu hỏi: {question}"
        )
        try:
            img_b64 = self._compress_image_b64(image_path)
            answer = self._call_provider(
                api_key=api_key,
                provider=provider,
                model=model,
                prompt=prompt,
                img_b64=img_b64,
                json_mode=False,
            )
            return answer or f"Đã xem ảnh '{camera_name}' lúc {captured_at_local}."
        except Exception as exc:
            logger.warning("Vision LLM Q&A failed: %s", exc)
            return (
                f"Không thể kết nối Vision LLM lúc này ({exc}). "
                f"Ảnh gần nhất của '{camera_name}' được chụp lúc {captured_at_local}."
            )


@lru_cache
def get_vision_llm_service() -> VisionLLMService:
    return VisionLLMService()
