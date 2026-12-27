"""Comprehensive Offline Test Suite for Phase 8 — Vision-First AI Brain with Smart LLM Cascade.

Zero external network calls, zero LLM tokens spent, zero GPU required.
Run inside container:
  docker compose exec -T homeguard python backend/scripts/test_phase8_vision_cascade.py
"""

from __future__ import annotations

import json
import shutil
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai_pipeline.face_recognizer import (  # noqa: E402
    FaceRecognizerStage,
    classify_face_lighting,
    compute_spoof_risk_heuristic,
)
from app.ai_pipeline.image_enhancer import enhance_low_light_if_needed  # noqa: E402
from app.ai_pipeline.interfaces import DetectionBox, PipelineContext, PipelineResult  # noqa: E402
from app.ai_pipeline.pose_estimator import PoseEstimator, analyze_pose_keypoints  # noqa: E402
from app.ai_pipeline.reid_appearance import extract_appearance_signature  # noqa: E402
from app.ai_pipeline.tamper_detector import compute_tiny_gray, evaluate_illumination_jump  # noqa: E402
from app.ai_pipeline.vision_llm import VisionLLMService  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.database import db_session, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Camera, Event, FaceEmbedding, KnownFace, SystemState, User  # noqa: E402
from app.schemas import CameraCreate  # noqa: E402
from app.services import camera_service, ingestion_service  # noqa: E402
from app.services.assistant_service import execute_readonly_tool  # noqa: E402
from app.services.auth_service import (  # noqa: E402
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    create_session_token,
)
from app.services.cache_service import HotCache, get_hot_cache  # noqa: E402
from app.services.event_service import cluster_false_positive_zones, record_false_positive_memory  # noqa: E402
from app.services.rule_engine import compute_offline_risk_and_behavior  # noqa: E402


def _make_structured_scene(brightness_offset: int = 0, add_person: bool = False) -> np.ndarray:
    """Create a synthetic textured courtyard image with walls/doors so Sobel edges are realistic."""
    base = np.full((240, 320, 3), 90 + brightness_offset, dtype=np.int16)
    # Architectural edges (gate, pillars, horizon)
    base[0:65, :] = 125 + brightness_offset
    base[65:240, 20:55] = 60 + brightness_offset
    base[65:240, 265:300] = 60 + brightness_offset
    base[90:210, 120:200] = 75 + brightness_offset
    img = np.clip(base, 0, 255).astype(np.uint8)
    if add_person:
        img[105:225, 140:188] = (20, 30, 210)
    return img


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
    cam1_id = f"vc_cam1_{suffix}"
    cam2_id = f"vc_cam2_{suffix}"
    face_id = None

    with db_session() as db:
        camera_service.create_camera(
            db,
            CameraCreate(
                id=cam1_id,
                name=f"Cổng chính VC {suffix}",
                min_ingest_interval_ms=0,
                fall_detection_enabled=True,
            ),
        )
        camera_service.create_camera(
            db,
            CameraCreate(
                id=cam2_id,
                name=f"Sân trong VC {suffix}",
                min_ingest_interval_ms=0,
                fall_detection_enabled=True,
            ),
        )

    try:
        # 1. Illumination Guard: skips uniform IR/floodlight jump, does NOT skip localized person silhouette
        g_day = compute_tiny_gray(_make_structured_scene(brightness_offset=-25, add_person=False))
        g_floodlight = compute_tiny_gray(_make_structured_scene(brightness_offset=+38, add_person=False))
        g_intruder = compute_tiny_gray(_make_structured_scene(brightness_offset=+38, add_person=True))

        is_jump, reason_jump = evaluate_illumination_jump(g_day, g_floodlight)
        is_jump_person, _ = evaluate_illumination_jump(g_day, g_intruder)
        assert is_jump is True, f"Expected uniform floodlight jump to be caught, got {is_jump}"
        assert is_jump_person is False, "Localized intruder silhouette MUST NOT be skipped as illumination jump!"

        # End-to-end ingestion Illumination skip counter check
        ok1, buf1 = cv2.imencode(".jpg", _make_structured_scene(-25, False))
        ok2, buf2 = cv2.imencode(".jpg", _make_structured_scene(+38, False))
        assert ok1 and ok2
        with db_session() as db:
            ingestion_service.process_snapshot_bytes(db, cam1_id, buf1.tobytes(), "f1.jpg", force_analyze=False)
            st2, _, _ = ingestion_service.process_snapshot_bytes(db, cam1_id, buf2.tobytes(), "f2.jpg", force_analyze=False)
            c1 = db.query(Camera).filter(Camera.id == cam1_id).first()
            assert st2 == "skipped_illumination"
            assert int(c1.skipped_illumination_frames or 0) >= 1
        print(f"[PASS] 1. Illumination Guard skipped uniform floodlight jump ({reason_jump}) & kept intruder")

        # 2. Adaptive Backlight: bright outer background (>220) + dark central subject (<75)
        backlit = np.full((240, 320, 3), 240, dtype=np.uint8)
        backlit[48:204, 64:256] = 38  # dark backlit doorway person area
        enh_img, was_enh, enh_reason = enhance_low_light_if_needed(backlit, enabled=True)
        before_center = float(np.mean(cv2.cvtColor(backlit[60:190, 80:240], cv2.COLOR_BGR2GRAY)))
        after_center = float(np.mean(cv2.cvtColor(enh_img[60:190, 80:240], cv2.COLOR_BGR2GRAY)))
        assert was_enh and enh_reason in {"adaptive_backlight", "harsh_backlight"}
        assert after_center > before_center + 15.0
        print(f"[PASS] 2. Adaptive Backlight ({enh_reason}: center lum {before_center:.1f} -> {after_center:.1f})")

        # 3. Multi-Frame IoU Tracker & Ghost Filter (`transient_single_frame`)
        tr_cache = HotCache()
        d_ghost = DetectionBox(label="person", confidence=0.49, bbox=[80, 40, 150, 210])
        is_ghost_1, _ = tr_cache.update_camera_tracks("cam_tr", [d_ghost], 320, 240, confidence_threshold=0.45, now_mono=100.0)
        assert is_ghost_1 is True and d_ghost.metadata["track_hits"] == 1

        d_hit2 = DetectionBox(label="person", confidence=0.52, bbox=[84, 42, 154, 212])
        is_ghost_2, dwell_2 = tr_cache.update_camera_tracks("cam_tr", [d_hit2], 320, 240, confidence_threshold=0.45, now_mono=104.5)
        assert is_ghost_2 is False and d_hit2.metadata["track_hits"] == 2 and dwell_2 >= 4.0

        # Forbidden zone single frame MUST NEVER be suppressed as transient ghost
        d_forb = DetectionBox(label="person", confidence=0.48, bbox=[10, 10, 70, 160], metadata={"zone_type": "forbidden"})
        is_ghost_forb, _ = tr_cache.update_camera_tracks("cam_forb", [d_forb], 320, 240, confidence_threshold=0.45, now_mono=200.0)
        assert is_ghost_forb is False
        print("[PASS] 3. Multi-Frame IoU Tracker & Ghost Filter (1-frame ghost suppressed, forbidden protected)")

        # 4. Offline Fall Pose (`not_installed` fallback + 4 posture labels)
        est = PoseEstimator()
        with patch.object(PoseEstimator, "model_path", new_callable=lambda: property(lambda _s: Path("/no/yolo11n-pose.onnx"))):
            assert est.status_code == "not_installed"
            sc_none, lbl_none, st_code = est.estimate_fall_pose(backlit)
            assert sc_none is None and lbl_none is None and st_code == "not_installed"

        k_stand = np.zeros((17, 3), dtype=np.float32)
        k_stand[5], k_stand[6], k_stand[11], k_stand[12] = [80, 50, 0.9], [108, 50, 0.9], [84, 130, 0.9], [104, 130, 0.9]
        sc_st, lb_st = analyze_pose_keypoints(k_stand, [65, 30, 125, 220], img_h=300, img_w=240)

        k_sit = np.zeros((17, 3), dtype=np.float32)
        k_sit[5], k_sit[6], k_sit[11], k_sit[12] = [80, 90, 0.9], [110, 90, 0.9], [85, 150, 0.9], [106, 150, 0.9]
        k_sit[13], k_sit[14] = [145, 155, 0.9], [150, 155, 0.9]
        sc_sit, lb_sit = analyze_pose_keypoints(k_sit, [65, 70, 165, 210], img_h=300, img_w=240)

        k_fall = np.zeros((17, 3), dtype=np.float32)
        k_fall[5], k_fall[6], k_fall[11], k_fall[12] = [48, 232, 0.9], [52, 236, 0.9], [168, 238, 0.9], [172, 240, 0.9]
        sc_fl, lb_fl = analyze_pose_keypoints(k_fall, [35, 210, 215, 265], img_h=300, prev_centroids=[(0.50, 0.42)], img_w=240)
        assert lb_st == "standing" and sc_st < 0.25
        assert lb_sit == "sitting" and sc_sit < 0.50
        assert lb_fl == "lying_or_fall_suspected" and sc_fl >= 0.80
        print(f"[PASS] 4. Offline Fall Pose labels ({lb_st}={sc_st}, {lb_sit}={sc_sit}, {lb_fl}={sc_fl})")

        # 5. Face ID Quality-Weighted Voting + FFT/Moiré Spoof Heuristic + Lighting + Active Learning
        dark_patch = np.full((80, 80, 3), 42, dtype=np.uint8)
        bright_patch = np.full((80, 80, 3), 210, dtype=np.uint8)
        assert classify_face_lighting(dark_patch) == "dark"
        assert classify_face_lighting(bright_patch) == "bright"

        # Synthetic periodic moiré grid + screen glare patch -> elevated spoof_risk_score
        moire_img = np.full((140, 140, 3), 130, dtype=np.uint8)
        yy, xx = np.indices((140, 140))
        grid_wave = ((np.sin(xx * 1.9) * np.cos(yy * 1.9)) * 95).astype(np.int16)
        for ch in range(3):
            moire_img[:, :, ch] = np.clip(130 + grid_wave, 0, 255).astype(np.uint8)
        moire_img[25:55, 25:65] = 253  # specular screen glare
        _is_sp, sp_risk, sp_reason = compute_spoof_risk_heuristic(moire_img, np.array([20, 20, 96, 96]))
        assert sp_risk >= 0.40, f"Expected elevated moiré/glare spoof risk, got {sp_risk} ({sp_reason})"

        # Quality-weighted voting & Active Learning near-threshold suggestion (never downgrades RED)
        v_good = np.zeros(128, dtype=np.float32)
        v_good[0] = 1.0
        v_noisy = np.zeros(128, dtype=np.float32)
        v_noisy[2] = 1.0
        raw_dir = settings.snapshots_dir / cam1_id / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        dummy_img_path = raw_dir / "vc_sample.jpg"
        cv2.imwrite(str(dummy_img_path), _make_person_bgr((30, 40, 200), (80, 50, 35)))

        with db_session() as db:
            kf = KnownFace(name=f"Mẹ VC {suffix}", trust_level="GREEN", always_allowed=True)
            db.add(kf)
            db.flush()
            face_id = kf.id
            # High-quality sample (95) vs low-quality sample (35), both 'normal' lighting -> missing_low_light_sample=True
            db.add_all(
                [
                    FaceEmbedding(
                        face_id=kf.id,
                        embedding_json=json.dumps([float(x) for x in v_good]),
                        sample_image_path=str(dummy_img_path),
                        quality_score=95.0,
                        lighting_condition="normal",
                    ),
                    FaceEmbedding(
                        face_id=kf.id,
                        embedding_json=json.dumps([float(x) for x in v_noisy]),
                        sample_image_path=str(dummy_img_path),
                        quality_score=35.0,
                        lighting_condition="bright",
                    ),
                ]
            )
            db.commit()
        get_hot_cache().invalidate("faces")

        # 5a. Quality-Weighted Voting rescue: q_rescue (0.50) passes 0.363 thanks to q=95 weighting over q=35 noise (unweighted ~0.279)
        q_rescue = np.zeros(128, dtype=np.float32)
        q_rescue[0] = 0.50
        q_rescue[1] = float(np.sqrt(1.0 - 0.50**2))

        # 5b. Near-threshold query vector (cosine 0.45 -> weighted score 0.355 in [0.283, 0.363)) -> stays RED + Active Learning suggestion
        q_near = np.zeros(128, dtype=np.float32)
        q_near[0] = 0.45
        q_near[1] = float(np.sqrt(1.0 - 0.45**2))
        stage = FaceRecognizerStage()
        p_ctx = PipelineContext(
            camera_id=cam1_id,
            camera_name="Cam 1",
            house_mode="away",
            confidence_threshold=0.45,
            raw_image_path=dummy_img_path,
            annotated_image_path=dummy_img_path,
            source="http",
            timestamp=datetime.now(timezone.utc),
            face_match_threshold=0.363,
            face_ambiguity_margin=0.05,
        )
        det_rescue = DetectionBox(label="person", confidence=0.92, bbox=[30, 20, 190, 280])
        det_p = DetectionBox(label="person", confidence=0.91, bbox=[30, 20, 190, 280])
        with patch("app.ai_pipeline.face_recognizer.get_face_engine") as m_fe:
            m_fe.return_value.is_ready = True
            m_fe.return_value.extract_best_face_in_crop.return_value = (q_rescue, 88.0, [], False, 0.05)
            dets_rescue, _ = stage.process(p_ctx, [det_rescue], _make_person_bgr((30, 40, 200), (80, 50, 35)))
            assert dets_rescue[0].metadata["trust_level"] == "GREEN", f"Expected weighted GREEN, got {dets_rescue[0].metadata}"

            m_fe.return_value.extract_best_face_in_crop.return_value = (q_near, 82.0, [], False, 0.08)
            dets_out, _ = stage.process(p_ctx, [det_p], _make_person_bgr((30, 40, 200), (80, 50, 35)))
            assert dets_out[0].metadata["trust_level"] == "RED", f"Expected RED near-threshold, got {dets_out[0].metadata}"
            assert dets_out[0].metadata.get("suggested_face_id") == face_id
        print(f"[PASS] 5. Face Quality-Weighted Voting, FFT/Moiré heuristic ({sp_risk}) & Active Learning (stays RED)")

        # 6. Cross-Camera HSV Re-ID (>= 0.72)
        rc = HotCache()
        s_a = extract_appearance_signature(_make_person_bgr((25, 35, 205), (85, 55, 35)), [55, 25, 185, 280])
        s_b = extract_appearance_signature(_make_person_bgr((30, 40, 198), (82, 52, 38)), [58, 25, 182, 278])
        assert s_a and s_b
        rc.record_person_appearance(cam1_id, "Cổng chính", "inc_vc_1", s_a[0], s_a[1])
        m_reid = rc.find_cross_camera_reid_match(cam2_id, s_b[0], s_b[1], incident_id="inc_vc_1")
        assert m_reid is not None and m_reid[0] >= 0.72
        print(f"[PASS] 6. Cross-Camera HSV Re-ID matched across incident ({m_reid[0]})")

        # 7. FP -> Ignore Zone Clustering & Deterministic Offline Risk Score (VN 23:30 late-night boost)
        late_night_utc = datetime(2026, 12, 24, 16, 45, tzinfo=timezone.utc)  # 23:45 VN (+07:00)
        daytime_utc = datetime(2026, 12, 25, 3, 0, tzinfo=timezone.utc)       # 10:00 VN (+07:00)
        rs_night, btag_forb, amb_forb = compute_offline_risk_and_behavior(
            house_mode="night",
            alert_level="RED",
            person_count=1,
            now_utc=late_night_utc,
            zone_priority_override="RED",
        )
        rs_day, _, _ = compute_offline_risk_and_behavior(
            house_mode="night",
            alert_level="RED",
            person_count=1,
            now_utc=daytime_utc,
        )
        rs_ghost, btag_ghost, amb_ghost = compute_offline_risk_and_behavior(
            house_mode="away",
            alert_level="YELLOW",
            person_count=1,
            now_utc=daytime_utc,
            transient_single_frame=True,
        )
        assert rs_night > rs_day and btag_forb == "intrusion_forbidden" and amb_forb is True
        assert rs_ghost == 22 and btag_ghost == "possible_false_positive" and amb_ghost is False

        with db_session() as db:
            for b_px in ([30, 40, 75, 130], [31, 42, 74, 128], [29, 39, 76, 131]):
                ev_fp = Event(
                    camera_id=cam2_id,
                    created_at=daytime_utc,
                    house_mode="away",
                    alert_level="YELLOW",
                    person_count=1,
                    is_false_positive=True,
                    detections_json=json.dumps([{"label": "person", "confidence": 0.5, "bbox": b_px}]),
                    raw_image_path=str(dummy_img_path),
                    annotated_image_path=str(dummy_img_path),
                    source="http",
                    notes="fp",
                )
                db.add(ev_fp)
                db.flush()
                record_false_positive_memory(db, ev_fp)
            db.commit()
            sug_z = cluster_false_positive_zones(db, cam2_id, days=14)
            assert len(sug_z) >= 1 and sug_z[0]["occurrences"] >= 3
        print(f"[PASS] 7. Deterministic Offline Risk Score (night={rs_night}, ghost={rs_ghost}) & 14d FP Ignore Cluster")

        # 8 & 9. Smart LLM Cascade Router (`ambiguous_only`), Quota Reservation (RED reserve) & Incident Dedup
        v_svc = VisionLLMService()
        with db_session() as db:
            st = db.query(SystemState).filter(SystemState.id == 1).first()
            with patch.object(v_svc._settings, "vision_llm_gate_mode", "ambiguous_only"), patch.object(
                v_svc._settings, "vision_llm_min_risk_score", 50
            ):
                # Ghost single-frame -> skipped_offline_ai
                ok_g, r_g = v_svc.evaluate_cascade_gate(
                    state=st, alert_level="YELLOW", offline_risk_score=65, is_ambiguous=True, transient_single_frame=True
                )
                assert not ok_g and r_g == "skipped_offline_ai"

                # GREEN family member -> skipped_offline_ai
                ok_fam, r_fam = v_svc.evaluate_cascade_gate(
                    state=st, alert_level="GREEN", offline_risk_score=12, is_ambiguous=False
                )
                assert not ok_fam and r_fam == "skipped_offline_ai"

                # Offline multi-frame confirmed Pose Fall -> skipped_offline_ai (0 tokens needed!)
                ok_pf, r_pf = v_svc.evaluate_cascade_gate(
                    state=st,
                    alert_level="RED",
                    offline_risk_score=94,
                    is_ambiguous=False,
                    pose_fall_score=0.86,
                    pose_fall_confirmed=True,
                    fall_enabled=True,
                )
                assert not ok_pf and r_pf == "skipped_offline_ai"

                # Ambiguous pose (0.58) or RED intrusion -> called_ambiguous
                ok_amb, r_amb = v_svc.evaluate_cascade_gate(
                    state=st,
                    alert_level="YELLOW",
                    offline_risk_score=66,
                    is_ambiguous=True,
                    pose_fall_score=0.58,
                    fall_enabled=True,
                )
                assert ok_amb and r_amb == "called_ambiguous"

            # Quota reservation test: max=100, reserve=25 -> at 76 calls, YELLOW is blocked, RED is allowed!
            orig_date, orig_calls = st.vision_daily_date, st.vision_daily_calls
            today_vn = datetime.now(timezone.utc).astimezone(
                __import__("zoneinfo").ZoneInfo(settings.timezone)
            ).strftime("%Y-%m-%d")
            try:
                st.vision_daily_date = today_vn
                st.vision_daily_calls = 76
                with patch.object(v_svc._settings, "vision_llm_max_daily_calls", 100), patch.object(
                    v_svc._settings, "vision_llm_reserve_red_calls", 25
                ):
                    assert v_svc._consume_daily_quota(db, st, is_high_priority=False) is False
                    assert v_svc._consume_daily_quota(db, st, is_high_priority=True) is True
            finally:
                st.vision_daily_date, st.vision_daily_calls = orig_date, orig_calls
                db.commit()

        # Incident Re-ID Dedup end-to-end check (Cam1 gets LLM description, Cam2 same outfit inherits without calling LLM!)
        person_jpg_ok, person_jpg_buf = cv2.imencode(".jpg", _make_person_bgr((25, 35, 205), (85, 55, 35)))
        assert person_jpg_ok
        fake_det = DetectionBox(label="person", confidence=0.88, bbox=[55, 25, 185, 280], metadata={"trust_level": "RED", "face_reason": "unknown_face"})

        def _fake_pipeline_run(ctx: PipelineContext) -> PipelineResult:
            ctx.annotated_image_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ctx.raw_image_path, ctx.annotated_image_path)
            return PipelineResult(
                person_count=1,
                detections=[fake_det],
                annotated_image_path=ctx.annotated_image_path,
                matched_faces=[{"name": None, "trust_level": "RED", "reason": "unknown_face"}],
                alert_override="RED",
                detected_classes=["person"],
            )

        with patch.object(ingestion_service, "get_ai_pipeline") as m_pipe, patch.object(
            VisionLLMService, "_call_provider", return_value='{"summary_vi": "Người mặc áo đỏ đi qua cổng.", "risk_hint": "high", "risk_score_refined": 82, "behavior_tag": "general_alert", "scene_reasoning_vi": "Người lạ ban ngày."}'
        ) as m_http:
            m_pipe.return_value.run.side_effect = _fake_pipeline_run
            with db_session() as db:
                st = db.query(SystemState).filter(SystemState.id == 1).first()
                prev_mode = st.house_mode
                prev_maint = st.maintenance_until
                prev_prov = st.vision_provider
                prev_calls = st.vision_daily_calls
                prev_date = st.vision_daily_date
                prev_amb = int(st.llm_called_ambiguous or 0)
                prev_dedup = int(st.llm_skipped_by_dedup or 0)
                try:
                    st.house_mode = "away"
                    st.maintenance_until = None
                    st.vision_provider = "gemini"
                    st.vision_daily_calls = 0
                    db.commit()
                    with patch.object(v_svc._settings, "vision_llm_api_key", "dummy_test_key_not_real"), patch.object(
                        v_svc._settings, "vision_llm_gate_mode", "ambiguous_only"
                    ):
                        _, _, ev1 = ingestion_service.process_snapshot_bytes(
                            db, cam1_id, person_jpg_buf.tobytes(), "c1.jpg", force_analyze=True
                        )
                        _, _, ev2 = ingestion_service.process_snapshot_bytes(
                            db, cam2_id, person_jpg_buf.tobytes(), "c2.jpg", force_analyze=True
                        )
                        assert ev1 is not None and ev2 is not None
                        assert ev1.incident_id == ev2.incident_id
                        assert ev2.llm_gate_decision == "skipped_dedup", (
                            f"Expected skipped_dedup, got ev1=({ev1.alert_level}, {ev1.llm_gate_decision}, {ev1.ai_description!r}), "
                            f"ev2=({ev2.alert_level}, {ev2.llm_gate_decision}, reid={ev2.reid_match_score})"
                        )
                        assert "Kế thừa Re-ID" in ev2.ai_description
                        assert m_http.call_count == 1, f"Expected 1 LLM call due to Re-ID dedup, got {m_http.call_count}"
                        db.refresh(st)
                        assert int(st.llm_skipped_by_dedup or 0) == prev_dedup + 1
                finally:
                    st.house_mode = prev_mode
                    st.maintenance_until = prev_maint
                    st.vision_provider = prev_prov
                    st.vision_daily_calls = prev_calls
                    st.vision_daily_date = prev_date
                    st.llm_called_ambiguous = prev_amb
                    st.llm_skipped_by_dedup = prev_dedup
                    db.commit()
        print("[PASS] 8-9. Cascade Router (`ambiguous_only`), Quota Reservation (RED reserve) & Incident Re-ID Dedup")

        # 10. Manual On-Demand `POST /api/events/{id}/analyze-ai` + Tool-Calling SQL/Trash Guard
        client = TestClient(app)
        temp_admin_id = None
        csrf_tok = uuid.uuid4().hex
        with db_session() as db:
            admin_user = db.query(User).filter(User.role == "admin", User.is_active.is_(True)).first()
            if admin_user is None:
                admin_user = User(
                    username=f"vc_admin_{suffix}",
                    password_hash="scrypt$16384$8$1$00$00",
                    role="admin",
                    is_active=True,
                )
                db.add(admin_user)
                db.commit()
                db.refresh(admin_user)
                temp_admin_id = admin_user.id
            raw_tok = create_session_token(admin_user)
            target_ev = db.query(Event).filter(Event.camera_id == cam2_id).order_by(Event.id.desc()).first()
            assert target_ev is not None
            target_ev_id = target_ev.id

        client.cookies.set(SESSION_COOKIE_NAME, raw_tok)
        client.cookies.set(CSRF_COOKIE_NAME, csrf_tok)
        allowed_origin = (settings.allowed_origin_list or ["http://localhost:8000"])[0]
        with patch.object(
            VisionLLMService,
            "_call_provider",
            return_value='{"summary_vi": "Phân tích sâu theo yêu cầu: đối tượng mặc áo đỏ đứng ở sân trong.", "risk_hint": "high", "risk_score_refined": 86, "behavior_tag": "loitering", "scene_reasoning_vi": "Soi kỹ từ ảnh crop."}',
        ), patch.object(v_svc._settings, "vision_llm_api_key", "dummy_test_key"), patch.object(
            v_svc._settings, "vision_llm_model_deep", "gemini-2.5-pro"
        ):
            with db_session() as db:
                st = db.query(SystemState).filter(SystemState.id == 1).first()
                orig_p = st.vision_provider
                orig_calls = st.vision_daily_calls
                orig_date = st.vision_daily_date
                orig_man = int(st.llm_called_manual or 0)
                st.vision_provider = "gemini"
                db.commit()
            try:
                r_man = client.post(
                    f"/api/events/{target_ev_id}/analyze-ai",
                    headers={"X-CSRF-Token": csrf_tok, "Origin": allowed_origin},
                )
                assert r_man.status_code == 200, f"analyze-ai failed: {r_man.status_code} {r_man.text}"
                body_man = r_man.json()
                assert body_man["llm_gate_decision"] == "called_manual"
                assert body_man["vision_model"] == "gemini-2.5-pro"
                assert "Phân tích sâu" in body_man["ai_description"]
            finally:
                with db_session() as db:
                    st = db.query(SystemState).filter(SystemState.id == 1).first()
                    st.vision_provider = orig_p
                    st.vision_daily_calls = orig_calls
                    st.vision_daily_date = orig_date
                    st.llm_called_manual = orig_man
                    if temp_admin_id is not None:
                        u_tmp = db.query(User).filter(User.id == temp_admin_id).first()
                        if u_tmp:
                            db.delete(u_tmp)
                    db.commit()

        with db_session() as db:
            try:
                execute_readonly_tool(db, "raw_sql", {"sql": "SELECT 1"})
                raise AssertionError("Must block unknown tool")
            except ValueError:
                pass
        print("[PASS] 10. On-Demand `POST /api/events/{id}/analyze-ai` (deep model + CSRF) & Tool-Calling Guard")

    finally:
        with db_session() as db:
            db.query(Event).filter(Event.camera_id.in_([cam1_id, cam2_id])).delete(synchronize_session=False)
            if face_id is not None:
                db.query(FaceEmbedding).filter(FaceEmbedding.face_id == face_id).delete(synchronize_session=False)
                kf = db.query(KnownFace).filter(KnownFace.id == face_id).first()
                if kf:
                    db.delete(kf)
            for cid in (cam1_id, cam2_id):
                cam = db.query(Camera).filter(Camera.id == cid).first()
                if cam:
                    db.delete(cam)
            db.commit()
        get_hot_cache().invalidate("faces", "cameras", "events")
        for cid in (cam1_id, cam2_id):
            shutil.rmtree(settings.snapshots_dir / cid, ignore_errors=True)
            shutil.rmtree(settings.storage_dir / "thumbnails" / cid, ignore_errors=True)
            shutil.rmtree(settings.ftp_root_dir / cid, ignore_errors=True)

    print("\nALL 10 PHASE 8 VISION-FIRST & SMART LLM CASCADE TESTS PASSED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
