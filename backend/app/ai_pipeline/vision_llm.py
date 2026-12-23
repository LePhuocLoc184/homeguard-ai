"""Phase 3 & 4: Lightweight Vision LLM client (Gemini / OpenAI-compatible / Mock).

Handles F11 (Vietnamese alert descriptions + suspicious_flags), F10 (optional fall
detection), and F20 (image Q&A for Quản gia AI) with image compression, daily quota
guard, per-camera cooldown, and safe fallback on errors or missing API keys.
"""

import base64
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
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
    """Structured analysis returned by Vision LLM for an event snapshot."""

    summary_vi: str
    risk_hint: str = "medium"
    suspicious_flags: List[str] = field(default_factory=list)
    fall_detected: bool = False
    fall_confidence: float = 0.0
    fall_reason_vi: Optional[str] = None
    provider: str = "mock"
    model: str = "mock"
    latency_ms: int = 0


class VisionLLMStage(PipelineStage):
    """Pipeline stage placeholder kept for modular pipeline compatibility."""

    name = "vision_llm"

    def process(
        self,
        context: PipelineContext,
        detections: List[DetectionBox],
        image: np.ndarray,
    ) -> Tuple[List[DetectionBox], List[str]]:
        return detections, []


class VisionLLMService:
    """Provider-agnostic Vision LLM client using httpx with strict quota & safety guards."""

    def __init__(self) -> None:
        self._settings = get_settings()

    def _compress_image_b64(self, image_path: Path) -> str:
        """Resize image to max side length and encode as compact JPEG base64."""
        img = cv2.imread(str(image_path))
        if img is None or img.size == 0:
            raise ValueError(f"Cannot read image for Vision LLM: {image_path}")

        h, w = img.shape[:2]
        max_side = max(self._settings.vision_max_image_side, 256)
        if max(h, w) > max_side:
            scale = max_side / float(max(h, w))
            new_w = max(1, int(round(w * scale)))
            new_h = max(1, int(round(h * scale)))
            img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)

        quality = min(95, max(30, self._settings.vision_jpeg_quality))
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not ok:
            raise RuntimeError("Failed to JPEG-encode image for Vision LLM")
        return base64.b64encode(buf.tobytes()).decode("ascii")

    def _consume_daily_quota(self, db: Session, state: SystemState) -> bool:
        """Reset daily counter on date change (Asia/Ho_Chi_Minh) and enforce max calls."""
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
        provider: str,
        model: str,
        prompt: str,
        img_b64: str,
        json_mode: bool = True,
    ) -> str:
        """Execute synchronous HTTP call via httpx without ever logging API keys."""
        api_key = self._settings.vision_llm_api_key.strip()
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
            base_url = self._settings.vision_llm_base_url.rstrip("/")
            url = f"{base_url}/chat/completions"
            body = {
                "model": model,
                "temperature": 0.2,
                "max_tokens": 380,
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
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()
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
            return VisionEventAnalysis(
                summary_vi=summary,
                risk_hint=risk,
                suspicious_flags=flags,
                fall_detected=fall_det,
                fall_confidence=fall_conf if fall_det else 0.0,
                fall_reason_vi=str(fall_reason).strip() if (fall_det and fall_reason) else None,
                provider=provider,
                model=model,
                latency_ms=latency_ms,
            )
        except (ValueError, TypeError):
            return VisionEventAnalysis(
                summary_vi=cleaned[:300] or "Đã phân tích ảnh nhưng không đọc được JSON.",
                risk_hint="medium",
                suspicious_flags=[],
                fall_detected=False,
                fall_confidence=0.0,
                fall_reason_vi=None,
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
    ) -> str:
        fall_instruction = (
            "Kiểm tra kỹ tư thế té ngã (F10): chỉ đặt fall_detected=true nếu thấy rõ người đang "
            "ngã/nằm sấp/nằm bất thường dưới sàn nhà hoặc sân; KHÔNG nhầm với ngồi ghế, ngồi làm việc, "
            "hay cúi nhặt đồ."
            if fall_enabled
            else "Đặt fall_detected=false, fall_confidence=0.0, fall_reason_vi=null."
        )
        return (
            "Bạn là trợ lý an ninh gia đình HomeGuard AI. Hãy quan sát ảnh camera và trả về DUY NHẤT "
            "một JSON hợp lệ (không thêm chữ ngoài JSON). Chỉ mô tả sự thật nhìn thấy trong ảnh, "
            "tuyệt đối không bịa đặt danh tính hay chi tiết không có.\n"
            f"Ngữ cảnh: Camera='{camera_name}', chế độ='{house_mode}', YOLO đếm được {person_count} người.\n"
            "Kiểm tra thêm các dấu hiệu khả nghi và điền vào `suspicious_flags` (chỉ chọn từ danh sách sau nếu thấy rõ):\n"
            "- \"face_concealed\": che kín mặt (khẩu trang + mũ trùm/nón bảo hiểm kín mặt)\n"
            "- \"dark_full_coverage\": mặc đồ tối màu che kín người\n"
            "- \"carrying_object\": cầm vật dài/túi lớn/công cụ khả nghi\n"
            "- \"loitering_near_entry\": cúi rình cửa hoặc đứng sát cửa ra vào\n"
            f"{fall_instruction}\n"
            "Schema JSON:\n"
            '{"summary_vi": "1-2 câu tiếng Việt ngắn gọn mô tả số người, trang phục/vật mang theo, vị trí, hành động", '
            '"risk_hint": "low|medium|high", '
            '"suspicious_flags": [], '
            '"fall_detected": false, '
            '"fall_confidence": 0.0, '
            '"fall_reason_vi": null}'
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
        bypass_cooldown: bool = False,
    ) -> Optional[VisionEventAnalysis]:
        """Run F11/F10 Vision LLM analysis with cooldown, quota, and safe fallback."""
        provider = (state.vision_provider or self._settings.vision_llm_provider).strip().lower()
        model = (state.vision_model or self._settings.vision_llm_model).strip()

        if not bypass_cooldown and camera.last_vision_call_at is not None:
            last_call = camera.last_vision_call_at
            if last_call.tzinfo is None:
                last_call = last_call.replace(tzinfo=timezone.utc)
            elapsed = (now - last_call).total_seconds()
            if elapsed < self._settings.vision_llm_cooldown_seconds:
                return None

        if provider != "mock" and not self._settings.vision_llm_api_key.strip():
            logger.warning(
                "VISION_LLM_PROVIDER=%s but VISION_LLM_API_KEY is empty; falling back to YOLO/Face alert.",
                provider,
            )
            return None

        if not self._consume_daily_quota(db, state):
            return None

        start_ts = time.perf_counter()
        if provider == "mock":
            fall_note = " Không phát hiện dấu hiệu té ngã." if camera.fall_detection_enabled else ""
            latency_ms = int((time.perf_counter() - start_ts) * 1000)
            camera.last_vision_call_at = now
            return VisionEventAnalysis(
                summary_vi=(
                    f"[MOCK] Ghi nhận {person_count} người tại '{camera.name}' "
                    f"trong chế độ {house_mode}.{fall_note}"
                ),
                risk_hint="high" if house_mode == "away" else "medium",
                suspicious_flags=[],
                fall_detected=False,
                fall_confidence=0.0,
                fall_reason_vi=None,
                provider="mock",
                model=model or "mock-vision",
                latency_ms=latency_ms,
            )

        try:
            img_b64 = self._compress_image_b64(image_path)
            prompt = self._build_event_prompt(
                camera_name=camera.name,
                house_mode=house_mode,
                person_count=person_count,
                fall_enabled=camera.fall_detection_enabled,
            )
            raw_text = self._call_provider(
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
        """Answer a Vietnamese natural-language question about a camera snapshot (F20)."""
        provider = (state.vision_provider or self._settings.vision_llm_provider).strip().lower()
        model = (state.vision_model or self._settings.vision_llm_model).strip()

        if provider != "mock" and not self._settings.vision_llm_api_key.strip():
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
