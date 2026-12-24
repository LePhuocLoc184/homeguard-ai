"""Isolated Wave 2 feature smoke tests (no mutation of production DB or .env)."""

import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ai_pipeline.interfaces import DetectionBox, PipelineContext, PipelineResult
from app.ai_pipeline.roi_filter import ROIFilterStage
from app.ai_pipeline.tamper_detector import (
    compute_edge_signature,
    compute_sharpness,
    compute_tiny_gray,
    detect_tamper,
    evaluate_frame_diff,
)
from app.database import Base
from app.models import Camera, Event, SystemState
from app.services.cache_service import get_hot_cache
from app.services.camera_service import compute_camera_heatmap
from app.services.ingestion_service import process_snapshot_bytes
from app.services.rule_engine import evaluate_camera_schedule


def _make_textured_frame(seed: int = 42, w: int = 640, h: int = 360) -> np.ndarray:
    img = np.zeros((h, w, 3), dtype=np.uint8)
    for y in range(0, h, 30):
        for x in range(0, w, 40):
            color = (40, 120, 200) if ((x // 40 + y // 30) % 2 == 0) else (220, 220, 220)
            cv2.rectangle(img, (x, y), (x + 38, y + 28), color, -1)
    cv2.putText(img, f"HG-{seed}", (40, 180), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (10, 10, 10), 4)
    return img


def _encode_jpg(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def test_frame_diff_skip() -> None:
    f1 = _make_textured_frame(1)
    g1 = compute_tiny_gray(f1)
    is_static, pct = evaluate_frame_diff(g1, g1.copy(), threshold_pct=0.8)
    assert is_static and pct == 0.0, f"Expected static identical frame, got {is_static}, {pct}"

    # Change inside an ignore zone -> should still be static
    f2 = f1.copy()
    cv2.rectangle(f2, (0, 0), (160, 120), (255, 255, 255), -1)
    ignore_roi = [
        {"name": "ignore_tl", "zone_type": "ignore", "points": [[0.0, 0.0], [0.3, 0.0], [0.3, 0.4], [0.0, 0.4]]}
    ]
    is_static_ign, pct_ign = evaluate_frame_diff(g1, compute_tiny_gray(f2), roi_polygons=ignore_roi, threshold_pct=0.8)
    assert is_static_ign, f"Expected ignore mask to keep static=True, got pct={pct_ign}"

    # Change outside ignore zone -> dynamic
    f3 = f1.copy()
    cv2.rectangle(f3, (350, 180), (580, 320), (0, 255, 0), -1)
    is_static_dyn, pct_dyn = evaluate_frame_diff(g1, compute_tiny_gray(f3), roi_polygons=ignore_roi, threshold_pct=0.8)
    assert not is_static_dyn and pct_dyn > 5.0, f"Expected dynamic frame, got pct={pct_dyn}"
    print("[PASS] 1. Static Scene Frame-Diff Skip + Ignore Mask")


def test_tamper_detection() -> None:
    sharp_img = _make_textured_frame(7)
    base_sharp = compute_sharpness(sharp_img)
    assert base_sharp > 80.0
    ref_edge = compute_edge_signature(compute_tiny_gray(sharp_img))

    # Occluded lens (2 black frames)
    black = np.zeros_like(sharp_img)
    res1 = detect_tamper(black, compute_tiny_gray(black), base_sharp, ref_edge, occluded_streak=0, blur_streak=0)
    assert not res1.flags and res1.occluded_streak == 1
    res2 = detect_tamper(black, compute_tiny_gray(black), base_sharp, ref_edge, occluded_streak=res1.occluded_streak, blur_streak=0)
    assert "tamper_occluded" in res2.flags, f"Expected tamper_occluded, got {res2}"

    # Heavy blur (2 frames)
    blurred = cv2.GaussianBlur(sharp_img, (51, 51), 0)
    b1 = detect_tamper(blurred, compute_tiny_gray(blurred), base_sharp, ref_edge, occluded_streak=0, blur_streak=0)
    b2 = detect_tamper(blurred, compute_tiny_gray(blurred), base_sharp, ref_edge, occluded_streak=0, blur_streak=b1.blur_streak)
    assert "tamper_blur" in b2.flags, f"Expected tamper_blur, got {b2}"

    # Shifted angle (completely different vertical stripes)
    shifted = np.zeros_like(sharp_img)
    for x in range(0, 640, 25):
        cv2.line(shifted, (x, 0), (x, 360), (255, 255, 255), 5)
    sh_res = detect_tamper(shifted, compute_tiny_gray(shifted), base_sharp, ref_edge, occluded_streak=0, blur_streak=0)
    assert "tamper_shifted" in sh_res.flags, f"Expected tamper_shifted, got {sh_res}"
    print("[PASS] 2. Camera Tamper Detection (occluded, blur, shifted)")


def test_tripwire_crossing() -> None:
    rf = ROIFilterStage()
    img = _make_textured_frame(2)
    tw_poly = [
        {
            "name": "Cổng",
            "zone_type": "tripwire",
            "points": [[0.1, 0.5], [0.9, 0.5]],
            "active_modes": ["away", "night"],
            "tripwire_direction": "in",
        }
    ]
    ctx_in = PipelineContext(
        camera_id="cam_test",
        camera_name="Test",
        house_mode="away",
        confidence_threshold=0.45,
        raw_image_path=Path("raw.jpg"),
        annotated_image_path=Path("ann.jpg"),
        source="test",
        timestamp=datetime.now(timezone.utc),
        roi_polygons=tw_poly,
        prev_centroids=[(0.5, 0.3)],
    )
    det_in = DetectionBox(label="person", confidence=0.9, bbox=[290.0, 200.0, 350.0, 300.0])  # center y=250/360=0.694
    filtered_in, _ = rf.process(ctx_in, [det_in], img)
    assert len(filtered_in) == 1 and det_in.metadata.get("tripwire_cross") == "in", f"Got {det_in.metadata}"

    ctx_out = PipelineContext(
        camera_id="cam_test",
        camera_name="Test",
        house_mode="away",
        confidence_threshold=0.45,
        raw_image_path=Path("raw.jpg"),
        annotated_image_path=Path("ann.jpg"),
        source="test",
        timestamp=datetime.now(timezone.utc),
        roi_polygons=tw_poly,
        prev_centroids=[(0.5, 0.7)],
    )
    det_out = DetectionBox(label="person", confidence=0.9, bbox=[290.0, 60.0, 350.0, 150.0])  # center y=105/360=0.291
    rf.process(ctx_out, [det_out], img)
    assert det_out.metadata.get("tripwire_cross") == "out", f"Got {det_out.metadata}"
    print("[PASS] 3. Virtual Tripwire Crossing (crossed_in / crossed_out)")


def test_per_camera_schedule() -> None:
    sched_json = json.dumps(
        [
            {
                "name": "Ca đêm",
                "start": "22:00",
                "end": "06:00",
                "days": [0, 1, 2, 3, 4, 5, 6],
                "enabled": True,
                "conf_override": 0.35,
                "fall_override": True,
                "notify_level_min": "RED",
            }
        ]
    )
    # 16:30 UTC == 23:30 VN (+07:00) -> inside 22:00-06:00
    night_utc = datetime(2026, 6, 10, 16, 30, tzinfo=timezone.utc)
    m_night = evaluate_camera_schedule(sched_json, night_utc, "Asia/Ho_Chi_Minh")
    assert m_night.rule_name == "Ca đêm" and m_night.conf_override == 0.35 and m_night.fall_override is True

    # 05:00 UTC == 12:00 VN (+07:00) -> outside 22:00-06:00
    noon_utc = datetime(2026, 6, 10, 5, 0, tzinfo=timezone.utc)
    m_noon = evaluate_camera_schedule(sched_json, noon_utc, "Asia/Ho_Chi_Minh")
    assert m_noon.rule_name is None
    print("[PASS] 4. Per-Camera Overnight Schedule in Asia/Ho_Chi_Minh (+07:00)")


def test_heatmap_and_package_state() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        db_file = tmp_dir / "wave2_test.db"
        engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=engine)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

        with SessionLocal() as db:
            db.add(SystemState(id=1, house_mode="away", updated_by="test"))
            cam = Camera(
                id="wave2_pkg_cam",
                name="Wave2 Pkg",
                ftp_username="wave2",
                ftp_password="secret",
                package_watch_enabled=True,
                tamper_enabled=False,
                min_ingest_interval_ms=0,
            )
            db.add(cam)
            db.flush()

            # 3 normal detections + 1 false positive (must be excluded from heatmap)
            raw_sample = tmp_dir / "hm.jpg"
            cv2.imwrite(str(raw_sample), _make_textured_frame(11, 640, 360))
            for i in range(3):
                db.add(
                    Event(
                        camera_id=cam.id,
                        created_at=datetime.now(timezone.utc) - timedelta(hours=i + 1),
                        house_mode="away",
                        alert_level="YELLOW",
                        person_count=1,
                        detections_json=json.dumps([{"label": "person", "confidence": 0.9, "bbox": [100, 100, 200, 200]}]),
                        raw_image_path=str(raw_sample),
                        annotated_image_path=str(raw_sample),
                        is_false_positive=False,
                    )
                )
            db.add(
                Event(
                    camera_id=cam.id,
                    created_at=datetime.now(timezone.utc),
                    house_mode="away",
                    alert_level="RED",
                    person_count=1,
                    detections_json=json.dumps([{"label": "person", "confidence": 0.9, "bbox": [400, 200, 500, 300]}]),
                    raw_image_path=str(raw_sample),
                    annotated_image_path=str(raw_sample),
                    is_false_positive=True,
                )
            )
            db.commit()

            get_hot_cache().invalidate("cameras")
            hm = compute_camera_heatmap(db, cam, days=7)
            assert hm.cols == 32 and hm.rows == 18 and hm.total_points == 3, f"Unexpected heatmap: {hm}"
            print("[PASS] 5. Detection Heatmap 32x18 + False Positive Exclusion")

            # Test Stateful Package Watch transitions using temporary snapshots dir & mocked AI pipeline
            from app.config import get_settings
            import shutil

            test_cam_dir = get_settings().snapshots_dir / cam.id
            try:
                with patch("app.services.ingestion_service.get_ai_pipeline") as mock_pipe, \
                     patch("app.services.ingestion_service.get_telegram_service") as mock_tg:
                    mock_tg.return_value.send_text_sync.return_value = False
                    mock_tg.return_value.send_alert_sync.return_value = False

                    img_bytes = _encode_jpg(_make_textured_frame(20))

                    # Step A: Package arrives -> state == 'present'
                    ann_tmp = tmp_dir / "ann_pkg.jpg"
                    ann_tmp.write_bytes(img_bytes)
                    mock_pipe.return_value.run.return_value = PipelineResult(
                        detections=[DetectionBox("suitcase", 0.85, [100, 100, 180, 180])],
                        person_count=0,
                        package_detected=True,
                        annotated_image_path=ann_tmp,
                    )
                    process_snapshot_bytes(db, cam.id, img_bytes, "p1.jpg", source="test", force_analyze=True)
                    db.refresh(cam)
                    assert cam.package_state == "present", f"Expected present, got {cam.package_state}"

                    # Step B: Package vanishes after 15s without GREEN face -> 'missing_alert' + RED event
                    cam.package_since_at = datetime.now(timezone.utc) - timedelta(seconds=15)
                    cam.last_snapshot_at = None
                    db.commit()
                    mock_pipe.return_value.run.return_value = PipelineResult(
                        detections=[],
                        person_count=0,
                        package_detected=False,
                        annotated_image_path=ann_tmp,
                    )
                    _, _, ev_miss = process_snapshot_bytes(db, cam.id, img_bytes, "p2.jpg", source="test", force_analyze=True)
                    db.refresh(cam)
                    assert cam.package_state == "missing_alert", f"Expected missing_alert, got {cam.package_state}"
                    assert ev_miss is not None and ev_miss.alert_level == "RED"
                    assert "package_missing" in json.loads(ev_miss.suspicious_flags_json)

                    # Step C: Reset to present (-15s), known GREEN face picks it up -> 'picked_up'
                    cam.package_state = "present"
                    cam.package_since_at = datetime.now(timezone.utc) - timedelta(seconds=15)
                    db.commit()
                    mock_pipe.return_value.run.return_value = PipelineResult(
                        detections=[DetectionBox("person", 0.9, [50, 50, 150, 250])],
                        person_count=1,
                        package_detected=False,
                        matched_faces=[{"name": "An", "trust_level": "GREEN", "reason": "matched"}],
                        alert_override="GREEN",
                        annotated_image_path=ann_tmp,
                    )
                    process_snapshot_bytes(db, cam.id, img_bytes, "p3.jpg", source="test", force_analyze=True)
                    db.refresh(cam)
                    assert cam.package_state == "picked_up", f"Expected picked_up, got {cam.package_state}"
                    print("[PASS] 6. Stateful Package Watch (present -> missing_alert & picked_up)")
            finally:
                if test_cam_dir.exists():
                    shutil.rmtree(test_cam_dir, ignore_errors=True)
                get_hot_cache().invalidate("cameras")


if __name__ == "__main__":
    test_frame_diff_skip()
    test_tamper_detection()
    test_tripwire_crossing()
    test_per_camera_schedule()
    test_heatmap_and_package_state()
    print("\nALL WAVE 2 SMOKE TESTS PASSED SUCCESSFULLY!")
