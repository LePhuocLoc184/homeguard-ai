"""Offline unit & integration test suite for Phase 8 — Smart AI Brain Upgrade.

Zero GPU and zero external network calls required. Run inside container:
  docker compose exec -T homeguard python backend/scripts/test_phase8_ai.py
"""

from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai_pipeline.face_recognizer import FaceRecognizerStage  # noqa: E402
from app.ai_pipeline.interfaces import DetectionBox, PipelineContext  # noqa: E402
from app.ai_pipeline.pose_estimator import (  # noqa: E402
    PoseEstimator,
    compute_keypoints_fall_score,
)
from app.ai_pipeline.reid_appearance import extract_appearance_signature  # noqa: E402
from app.ai_pipeline.vision_llm import (  # noqa: E402
    VisionLLMService,
    build_scene_context,
    extract_subject_crop,
)
from app.config import get_settings  # noqa: E402
from app.database import db_session, init_db  # noqa: E402
from app.models import Camera, Event, FaceEmbedding, KnownFace, SystemState  # noqa: E402
from app.schemas import CameraCreate  # noqa: E402
from app.services import camera_service  # noqa: E402
from app.services.assistant_service import execute_readonly_tool, get_assistant_service  # noqa: E402
from app.services.cache_service import HotCache, get_hot_cache  # noqa: E402
from app.services.event_service import cluster_false_positive_zones, record_false_positive_memory  # noqa: E402


def _make_person_bgr(shirt: tuple[int, int, int], pants: tuple[int, int, int]) -> np.ndarray:
    img = np.full((300, 240, 3), (110, 110, 110), dtype=np.uint8)
    img[30:85, 80:160] = (45, 50, 60)
    img[85:185, 65:175] = shirt
    img[185:275, 70:170] = pants
    return img


def main() -> int:
    init_db()
    settings = get_settings()
    suffix = uuid.uuid4().hex[:6]
    cam_a_id = f"p8_cam_a_{suffix}"
    cam_b_id = f"p8_cam_b_{suffix}"
    tmp_files: list[Path] = []

    with db_session() as db:
        cam_a = camera_service.create_camera(
            db, CameraCreate(id=cam_a_id, name=f"Cổng trước P8 {suffix}", group_name="Ngoài trời")
        )
        cam_b = camera_service.create_camera(
            db, CameraCreate(id=cam_b_id, name=f"Hành lang P8 {suffix}", group_name="Trong nhà")
        )

    face_profile_id = None
    try:
        # 1. Scene Context (10m window + recent FP memory + excludes soft-deleted) + Risk Score + Smart Routing + Crop
        now = datetime.now(timezone.utc)
        raw_dir = settings.snapshots_dir / cam_a_id / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        sample_raw = raw_dir / "scene_test.jpg"
        cv2.imwrite(str(sample_raw), _make_person_bgr((20, 40, 200), (50, 50, 80)))
        tmp_files.append(sample_raw)

        with db_session() as db:
            ca = db.query(Camera).filter(Camera.id == cam_a_id).first()
            ev_recent = Event(
                camera_id=cam_a_id,
                created_at=now - timedelta(minutes=4),
                house_mode="away",
                alert_level="YELLOW",
                person_count=1,
                raw_image_path=str(sample_raw),
                annotated_image_path=str(sample_raw),
                ai_description="Shipper đứng trước cổng bấm chuông.",
                behavior_tag="delivery",
                source="http",
                notes="test",
            )
            ev_deleted = Event(
                camera_id=cam_a_id,
                created_at=now - timedelta(minutes=2),
                deleted_at=now - timedelta(minutes=1),
                house_mode="away",
                alert_level="RED",
                person_count=1,
                raw_image_path=str(sample_raw),
                annotated_image_path=str(sample_raw),
                ai_description="ĐÃ XÓA THÙNG RÁC KHÔNG ĐƯỢC LỌT VÀO CONTEXT",
                source="http",
                notes="deleted",
            )
            ev_fp = Event(
                camera_id=cam_a_id,
                created_at=now - timedelta(days=1),
                house_mode="night",
                alert_level="YELLOW",
                person_count=1,
                is_false_positive=True,
                raw_image_path=str(sample_raw),
                annotated_image_path=str(sample_raw),
                ai_description="Cành cây đu đưa dưới đèn hồng ngoại.",
                source="http",
                notes="fp",
            )
            db.add_all([ev_recent, ev_deleted, ev_fp])
            db.commit()

            ctx = build_scene_context(db, ca, "away", now, crossed_in=1, crossed_out=0, pose_fall_score=0.68)
            assert len(ctx["recent_10m_events"]) == 1, f"Expected 1 non-deleted recent event, got {ctx['recent_10m_events']}"
            assert "Shipper" in ctx["recent_10m_events"][0]["summary"]
            assert any("Cành cây" in s for s in ctx["known_false_positives"])
            assert ctx["pose_fall_score"] == 0.68

            v_svc = VisionLLMService()
            parsed = v_svc._parse_event_response(
                raw_text='```json\n{"summary_vi": "Người lạ che mặt lảng vảng sát cổng.", "risk_hint": "high", "risk_score": 88, "behavior_tag": "suspicious_concealed", "scene_reasoning_vi": "Xuất hiện ban đêm khi vắng nhà và che kín mặt.", "suspicious_flags": ["face_concealed"]}\n```',
                fall_enabled=True,
                provider="gemini",
                model="gemini-2.5-flash",
                latency_ms=320,
                house_mode="night",
            )
            assert parsed.risk_score == 88
            assert parsed.behavior_tag == "suspicious_concealed"
            assert "face_concealed" in parsed.suspicious_flags

            crop = extract_subject_crop(
                _make_person_bgr((20, 40, 200), (50, 50, 80)),
                [DetectionBox(label="person", confidence=0.9, bbox=[60, 25, 180, 280])],
            )
            assert crop is not None and crop.shape[0] > 100

            st = db.query(SystemState).filter(SystemState.id == 1).first()
            with patch.object(v_svc._settings, "vision_llm_enable_deep_on_red", True), patch.object(
                v_svc._settings, "vision_llm_model_deep", "gemini-2.5-pro"
            ):
                assert v_svc.select_vision_model(st, alert_level="RED") == "gemini-2.5-pro"
                assert v_svc.select_vision_model(st, alert_level="YELLOW", fall_enabled=False) != "gemini-2.5-pro"
        print("[PASS] 1. Scene-Aware LLM context (10m + FP memory, trash excluded), Risk Score, Crop & Smart Routing")

        # 2. Pose Estimator clean fallback when .onnx absent + keypoint fall geometry
        est = PoseEstimator()
        with patch.object(PoseEstimator, "model_path", new_callable=lambda: property(lambda _self: Path("/nonexistent/yolo11n-pose.onnx"))):
            assert not est.is_ready
            assert est.status_code == "not_installed"
            score_none, lbl = est.estimate_fall_score(_make_person_bgr((10, 20, 30), (40, 50, 60)))
            assert score_none is None and lbl == "not_installed"

        kpts_up = np.zeros((17, 3), dtype=np.float32)
        kpts_up[5], kpts_up[6] = [80, 50, 0.9], [110, 50, 0.9]
        kpts_up[11], kpts_up[12] = [84, 130, 0.9], [106, 130, 0.9]
        s_up = compute_keypoints_fall_score(kpts_up, [60, 30, 130, 220], img_h=300, img_w=240)

        kpts_fall = np.zeros((17, 3), dtype=np.float32)
        kpts_fall[5], kpts_fall[6] = [50, 230, 0.9], [55, 235, 0.9]
        kpts_fall[11], kpts_fall[12] = [165, 236, 0.9], [170, 240, 0.9]
        s_fall = compute_keypoints_fall_score(
            kpts_fall, [35, 210, 215, 265], img_h=300, prev_centroids=[(0.52, 0.42)], img_w=240
        )
        assert s_up < 0.25 and s_fall >= 0.80, f"Unexpected pose scores upright={s_up}, fallen={s_fall}"
        print(f"[PASS] 2. Offline Pose clean fallback + Fall geometry (upright={s_up}, fallen={s_fall})")

        # 3. Cross-Camera HSV 3-Stripe Re-ID
        local_cache = HotCache()
        img_red_shirt = _make_person_bgr((25, 35, 210), (85, 55, 35))
        img_red_shirt_cam2 = _make_person_bgr((30, 42, 200), (80, 50, 38))
        img_cyan_shirt = _make_person_bgr((215, 200, 30), (200, 200, 200))

        sig_a = extract_appearance_signature(img_red_shirt, [60, 25, 180, 280])
        sig_b_same = extract_appearance_signature(img_red_shirt_cam2, [62, 26, 178, 279])
        sig_b_diff = extract_appearance_signature(img_cyan_shirt, [60, 25, 180, 280])
        assert sig_a and sig_b_same and sig_b_diff

        local_cache.record_person_appearance(cam_a_id, "Cổng trước", "inc_test_1", sig_a[0], sig_a[1])
        hit_same = local_cache.find_cross_camera_reid_match(cam_b_id, sig_b_same[0], sig_b_same[1], incident_id="inc_test_1")
        hit_diff = local_cache.find_cross_camera_reid_match(cam_b_id, sig_b_diff[0], sig_b_diff[1], incident_id="inc_test_1")
        assert hit_same is not None and hit_same[0] >= 0.80 and hit_same[1] == "Cổng trước"
        assert hit_diff is None or hit_diff[0] < 0.55
        print(f"[PASS] 3. Cross-Camera Appearance Re-ID (same={hit_same[0]}, diff={hit_diff[0] if hit_diff else 0.0})")

        # 4. Near-Threshold Active Learning Suggestion (keeps RED, suggests face_id, blocks low-quality/spoof)
        base_vec = np.zeros(128, dtype=np.float32)
        base_vec[0] = 1.0
        # Target cosine similarity = 0.33 (within [0.363 - 0.08, 0.363) = [0.283, 0.363))
        cos_val = 0.33
        query_vec = np.zeros(128, dtype=np.float32)
        query_vec[0] = cos_val
        query_vec[1] = float(np.sqrt(1.0 - cos_val * cos_val))

        with db_session() as db:
            kf = KnownFace(name=f"Bố P8 {suffix}", trust_level="GREEN", always_allowed=True)
            db.add(kf)
            db.flush()
            face_profile_id = kf.id
            db.add(
                FaceEmbedding(
                    face_id=kf.id,
                    embedding_json=json.dumps([float(v) for v in base_vec]),
                    sample_image_path=str(sample_raw),
                    quality_score=82.0,
                )
            )
            db.commit()
        get_hot_cache().invalidate("faces")

        stage = FaceRecognizerStage()
        p_ctx = PipelineContext(
            camera_id=cam_a_id,
            camera_name="Cam A",
            house_mode="away",
            confidence_threshold=0.45,
            raw_image_path=sample_raw,
            annotated_image_path=sample_raw,
            source="http",
            timestamp=now,
            face_match_threshold=0.363,
            face_ambiguity_margin=0.05,
        )
        det_box = DetectionBox(label="person", confidence=0.92, bbox=[40, 20, 190, 280])
        with patch("app.ai_pipeline.face_recognizer.get_face_engine") as mock_fe_getter:
            mock_engine = mock_fe_getter.return_value
            mock_engine.is_ready = True
            # High quality (78 >= 60), not spoof -> should suggest kf.id while keeping trust_level == RED!
            mock_engine.extract_best_face_in_crop.return_value = (query_vec, 78.0, [], False)
            out_dets, _notes = stage.process(p_ctx, [det_box], img_red_shirt)
            assert out_dets[0].metadata["trust_level"] == "RED", "Security breach: near-threshold must stay RED!"
            assert out_dets[0].metadata.get("suggested_face_id") == face_profile_id

            # Low quality (42 < 60) -> MUST NOT suggest Active Learning!
            det_blur = DetectionBox(label="person", confidence=0.92, bbox=[40, 20, 190, 280])
            mock_engine.extract_best_face_in_crop.return_value = (query_vec, 42.0, ["Ảnh hơi mờ"], False)
            out_blur, _ = stage.process(p_ctx, [det_blur], img_red_shirt)
            assert out_blur[0].metadata.get("suggested_face_id") is None
        print("[PASS] 4. Active Learning 1-click suggestion (near-threshold keeps RED, blocks blurry/concealed)")

        # 5. Hybrid Tool-Calling Guard (blocks SQL/unknown tools, excludes trash, 6-turn memory)
        with db_session() as db:
            try:
                execute_readonly_tool(db, "execute_raw_sql", {"sql": "DROP TABLE events"})
                raise AssertionError("Should have rejected unknown tool")
            except ValueError:
                pass

            try:
                execute_readonly_tool(db, "search_events", {"keyword": "abc; DROP TABLE audit_logs--"})
                raise AssertionError("Should have rejected SQL injection pattern")
            except ValueError:
                pass

            res_ev, _, _ = execute_readonly_tool(db, "search_events", {"camera_id": cam_a_id, "hours": 24, "limit": 99})
            assert len(res_ev["events"]) <= 15
            assert all("ĐÃ XÓA THÙNG RÁC" not in e["summary"] for e in res_ev["events"])

            # Verify 6-turn rolling short-term session memory
            sess_id = f"test_sess_{suffix}"
            asst = get_assistant_service()
            for turn_i in range(5):
                asst.answer_question(db, f"Hôm nay có mấy sự kiện lần {turn_i}?", session_key=sess_id)
            hist = get_hot_cache().get_assistant_history(sess_id)
            assert len(hist) == 6, f"Expected rolling 6 turns max, got {len(hist)}"
        print("[PASS] 5. Hybrid Tool-Calling security guard (no SQL, no trash) + 6-turn short-term memory")

        # 6. 14-day False Positive IoU (>=0.5, >=3 occurrences) -> Ignore Zone Suggestion
        with db_session() as db:
            fp_boxes_px = [
                [24, 36, 60, 126],
                [25, 38, 59, 124],
                [23, 35, 61, 125],
            ]
            last_fp_ev = None
            for b_px in fp_boxes_px:
                ev_f = Event(
                    camera_id=cam_b_id,
                    created_at=now - timedelta(hours=2),
                    house_mode="away",
                    alert_level="YELLOW",
                    person_count=1,
                    is_false_positive=True,
                    detections_json=json.dumps([{"label": "person", "confidence": 0.51, "bbox": b_px}]),
                    raw_image_path=str(sample_raw),
                    annotated_image_path=str(sample_raw),
                    source="http",
                    notes="tree wind",
                )
                db.add(ev_f)
                db.flush()
                record_false_positive_memory(db, ev_f)
                last_fp_ev = ev_f
            db.commit()

            zones = cluster_false_positive_zones(db, cam_b_id, days=14, iou_threshold=0.50, min_occurrences=3)
            assert len(zones) >= 1 and zones[0]["occurrences"] >= 3
            assert last_fp_ev.suggested_ignore_zone_json is not None
        print("[PASS] 6. 14-day False-Positive IoU clustering (>=3 hits) -> Suggested Ignore Zone")

        # 7. Golden Evaluation CLI execution
        from scripts.eval_ai_quality import evaluate_live_database, run_golden_benchmark

        bench = run_golden_benchmark()
        live_eval = evaluate_live_database(days=14)
        assert bench["fp_reduction_pct"] >= 70.0
        assert bench["intruder_recall_after_pct"] == 100.0
        assert "live_fp_rate_pct" in live_eval
        print("[PASS] 7. Golden Evaluation CLI (`eval_ai_quality.py`) verified")

    finally:
        with db_session() as db:
            if face_profile_id is not None:
                kf = db.query(KnownFace).filter(KnownFace.id == face_profile_id).first()
                if kf:
                    db.delete(kf)
            for cid in (cam_a_id, cam_b_id):
                cam = db.query(Camera).filter(Camera.id == cid).first()
                if cam:
                    db.delete(cam)
            db.commit()
        get_hot_cache().invalidate("faces")
        import shutil
        for cid in (cam_a_id, cam_b_id):
            shutil.rmtree(settings.snapshots_dir / cid, ignore_errors=True)
            shutil.rmtree(settings.ftp_root_dir / cid, ignore_errors=True)

    print("\nALL PHASE 8 SMART AI BRAIN TESTS PASSED (7/7)!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
