"""Thread-safe TTL + write-invalidated cache for hot runtime config & NumPy SFace matrix (Phase 6)."""

import hashlib
import json
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Deque, Dict, List, Optional, Tuple

import numpy as np


def _l2_norm(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=-1, keepdims=True)
    norms = np.where(norms > 1e-8, norms, 1.0)
    return mat / norms


@dataclass
class CachedFaceIndex:
    """Stacked float32 L2-normalized embedding matrix for ultra-fast matrix-vector face search."""

    sample_matrix: Optional[np.ndarray]  # shape (N_samples, 128)
    sample_profile_idx: np.ndarray       # shape (N_samples,)
    sample_weights: np.ndarray           # shape (N_samples,) quality weight in [0.35, 1.0]
    centroid_matrix: Optional[np.ndarray]  # shape (N_profiles, 128)
    profiles: List[Dict[str, Any]]
    built_at: float


@dataclass
class ShortTermTrack:
    """Lightweight per-camera IoU + Centroid object track in RAM (TTL 60s)."""

    track_id: int
    cls: str
    bbox_norm: List[float]
    centroid: Tuple[float, float]
    anchor_centroid: Tuple[float, float]
    anchor_since: float
    first_seen: float
    last_seen: float
    hits: int
    avg_conf: float


@dataclass
class CachedPersonAppearance:
    """Compact RAM entry (<250 bytes) for Cross-Camera Appearance Re-ID within 10-min TTL."""

    mono_ts: float
    camera_id: str
    camera_name: str
    incident_id: Optional[str]
    vec: np.ndarray
    aspect_hw: float


class CameraRuntimeState:
    """Per-camera ephemeral CV state in RAM (frame-diff, tamper streaks, tripwire centroids, latency)."""

    def __init__(self) -> None:
        self.last_thumb_gray: Optional[np.ndarray] = None
        self.last_ingest_mono: float = 0.0
        self.tamper_occluded_streak: int = 0
        self.tamper_blur_streak: int = 0
        self.ref_edge_map: Optional[np.ndarray] = None
        self.ref_edge_path: str = ""
        self.prev_centroids: List[Tuple[float, float]] = []
        self.prev_centroids_mono: float = 0.0
        self.ai_latencies_ms: List[float] = []
        self.tracks: List[ShortTermTrack] = []
        self.next_track_id: int = 1
        self.pose_high_streak: int = 0


class HotCache:
    """In-memory hot cache with instant invalidation on mutations."""

    def __init__(self, ttl_seconds: float = 30.0) -> None:
        self._ttl = ttl_seconds
        self._lock = threading.RLock()
        self._face_index: Optional[CachedFaceIndex] = None
        self._face_version: int = 0
        self._cameras_meta: Optional[Tuple[float, List[Dict[str, Any]]]] = None
        self._state_meta: Optional[Tuple[float, Dict[str, Any]]] = None
        self._camera_runtime: Dict[str, CameraRuntimeState] = {}
        self._heatmap_cache: Dict[Tuple[str, int], Tuple[float, Dict[str, Any]]] = {}
        self._micro_cache: Dict[str, Tuple[float, str, Dict[str, Any]]] = {}
        self._global_ai_latencies: Deque[float] = deque(maxlen=200)
        self._auth_fail_db_last: Dict[str, float] = {}
        self._appearances: Deque[CachedPersonAppearance] = deque(maxlen=120)
        self._assistant_sessions: Dict[str, Tuple[float, Deque[Dict[str, str]]]] = {}
        self._manual_analyze_last: Dict[int, float] = {}

    def should_allow_manual_analyze(self, event_id: int, cooldown_s: float = 6.0) -> bool:
        now = time.monotonic()
        with self._lock:
            last = self._manual_analyze_last.get(event_id, 0.0)
            if (now - last) < cooldown_s:
                return False
            self._manual_analyze_last[event_id] = now
            return True

    def update_camera_tracks(
        self,
        camera_id: str,
        detections: List[Any],
        img_w: int,
        img_h: int,
        confidence_threshold: float = 0.45,
        now_mono: Optional[float] = None,
        ttl_s: float = 60.0,
        max_tracks: int = 20,
    ) -> Tuple[bool, float]:
        """Match detections against short-term camera tracks via NumPy IoU + centroid distance.

        Mutates `det.metadata` with `track_id`, `track_hits`, `track_dwell_s`.
        Returns `(transient_single_frame, max_person_dwell_s)`.
        """
        now = now_mono if now_mono is not None else time.monotonic()
        w_f = float(max(img_w, 1))
        h_f = float(max(img_h, 1))

        with self._lock:
            rt = self.get_camera_runtime(camera_id)
            rt.tracks = [t for t in rt.tracks if (now - t.last_seen) <= ttl_s]
            used_track_ids: set[int] = set()
            person_dets = []
            max_person_dwell = 0.0

            for det in detections:
                if len(det.bbox) < 4:
                    continue
                nb = [
                    max(0.0, min(1.0, float(det.bbox[0]) / w_f)),
                    max(0.0, min(1.0, float(det.bbox[1]) / h_f)),
                    max(0.0, min(1.0, float(det.bbox[2]) / w_f)),
                    max(0.0, min(1.0, float(det.bbox[3]) / h_f)),
                ]
                cx = (nb[0] + nb[2]) * 0.5
                cy = (nb[1] + nb[3]) * 0.5

                best_tr: Optional[ShortTermTrack] = None
                best_score = -1.0
                for tr in rt.tracks:
                    if tr.track_id in used_track_ids or tr.cls != det.label:
                        continue
                    ix1 = max(nb[0], tr.bbox_norm[0])
                    iy1 = max(nb[1], tr.bbox_norm[1])
                    ix2 = min(nb[2], tr.bbox_norm[2])
                    iy2 = min(nb[3], tr.bbox_norm[3])
                    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
                    area_a = max(1e-6, (nb[2] - nb[0]) * (nb[3] - nb[1]))
                    area_b = max(1e-6, (tr.bbox_norm[2] - tr.bbox_norm[0]) * (tr.bbox_norm[3] - tr.bbox_norm[1]))
                    iou = inter / (area_a + area_b - inter + 1e-6)
                    dist = ((cx - tr.centroid[0]) ** 2 + (cy - tr.centroid[1]) ** 2) ** 0.5
                    if iou >= 0.22 or dist <= 0.18:
                        match_score = iou + max(0.0, 0.22 - dist)
                        if match_score > best_score:
                            best_score = match_score
                            best_tr = tr

                if best_tr is not None:
                    used_track_ids.add(best_tr.track_id)
                    best_tr.bbox_norm = nb
                    best_tr.centroid = (cx, cy)
                    best_tr.last_seen = now
                    best_tr.hits += 1
                    best_tr.avg_conf = round(
                        (best_tr.avg_conf * (best_tr.hits - 1) + float(det.confidence)) / best_tr.hits,
                        4,
                    )
                    anchor_dist = (
                        (cx - best_tr.anchor_centroid[0]) ** 2
                        + (cy - best_tr.anchor_centroid[1]) ** 2
                    ) ** 0.5
                    if anchor_dist > 0.16:
                        best_tr.anchor_centroid = (cx, cy)
                        best_tr.anchor_since = now
                    dwell_s = max(0.0, now - best_tr.anchor_since)
                    tr_obj = best_tr
                else:
                    tid = rt.next_track_id
                    rt.next_track_id += 1
                    tr_obj = ShortTermTrack(
                        track_id=tid,
                        cls=det.label,
                        bbox_norm=nb,
                        centroid=(cx, cy),
                        anchor_centroid=(cx, cy),
                        anchor_since=now,
                        first_seen=now,
                        last_seen=now,
                        hits=1,
                        avg_conf=round(float(det.confidence), 4),
                    )
                    rt.tracks.append(tr_obj)
                    used_track_ids.add(tid)
                    dwell_s = 0.0

                det.metadata["track_id"] = tr_obj.track_id
                det.metadata["track_hits"] = tr_obj.hits
                det.metadata["track_dwell_s"] = round(dwell_s, 1)
                if det.label == "person":
                    person_dets.append((det, tr_obj))
                    if dwell_s > max_person_dwell:
                        max_person_dwell = dwell_s

            if len(rt.tracks) > max_tracks:
                rt.tracks.sort(key=lambda t: t.last_seen, reverse=True)
                rt.tracks = rt.tracks[:max_tracks]

        # Ghost filter: 1-frame near-threshold person detections outside strict `forbidden` zone
        transient = False
        if person_dets:
            all_single_borderline = all(
                tr.hits == 1
                and float(d.confidence) < (confidence_threshold + 0.10)
                and d.metadata.get("zone_type") != "forbidden"
                for d, tr in person_dets
            )
            transient = all_single_borderline

        return transient, round(max_person_dwell, 1)

    def record_person_appearance(
        self,
        camera_id: str,
        camera_name: str,
        incident_id: Optional[str],
        vec: np.ndarray,
        aspect_hw: float,
    ) -> None:
        now = time.monotonic()
        with self._lock:
            self._appearances.append(
                CachedPersonAppearance(
                    mono_ts=now,
                    camera_id=camera_id,
                    camera_name=camera_name,
                    incident_id=incident_id,
                    vec=vec,
                    aspect_hw=aspect_hw,
                )
            )

    def find_cross_camera_reid_match(
        self,
        camera_id: str,
        vec: np.ndarray,
        aspect_hw: float,
        incident_id: Optional[str] = None,
        ttl_s: float = 600.0,
    ) -> Optional[Tuple[float, str]]:
        """Find best appearance match from a DIFFERENT camera within TTL (prioritizing same incident)."""
        from app.ai_pipeline.reid_appearance import compare_appearance

        now = time.monotonic()
        with self._lock:
            valid = [e for e in self._appearances if (now - e.mono_ts) <= ttl_s]
            self._appearances = deque(valid, maxlen=120)
            candidates = [e for e in valid if e.camera_id != camera_id]

        if not candidates:
            return None

        best_score = 0.0
        best_cam_name = ""
        for entry in candidates:
            if incident_id and entry.incident_id and entry.incident_id != incident_id:
                continue
            sim = compare_appearance(vec, aspect_hw, entry.vec, entry.aspect_hw)
            if sim > best_score:
                best_score = sim
                best_cam_name = entry.camera_name
        if best_score <= 0.0 or not best_cam_name:
            return None
        return best_score, best_cam_name

    def get_assistant_history(
        self, session_key: str, ttl_s: float = 1800.0
    ) -> List[Dict[str, str]]:
        """Return up to 6 recent chat turns for a session, evicting sessions older than 30 min."""
        now = time.monotonic()
        with self._lock:
            expired = [k for k, (ts, _) in self._assistant_sessions.items() if (now - ts) > ttl_s]
            for k in expired:
                self._assistant_sessions.pop(k, None)
            item = self._assistant_sessions.get(session_key)
            if not item:
                return []
            return list(item[1])

    def append_assistant_turn(
        self,
        session_key: str,
        role: str,
        content: str,
        max_turns: int = 6,
        ttl_s: float = 1800.0,
    ) -> None:
        now = time.monotonic()
        clean = (content or "").strip()[:700]
        if not clean:
            return
        with self._lock:
            expired = [k for k, (ts, _) in self._assistant_sessions.items() if (now - ts) > ttl_s]
            for k in expired:
                self._assistant_sessions.pop(k, None)
            existing = self._assistant_sessions.get(session_key)
            q: Deque[Dict[str, str]] = (
                existing[1] if existing is not None else deque(maxlen=max_turns)
            )
            q.append({"role": role, "content": clean})
            self._assistant_sessions[session_key] = (now, q)

    def clear_assistant_session(self, session_key: str) -> bool:
        with self._lock:
            return self._assistant_sessions.pop(session_key, None) is not None

    def should_record_auth_failure(self, key: str, min_interval_s: float = 5.0) -> bool:
        """Rate-limit DB telemetry updates on repeated bad tokens or brute-force FTP attempts."""
        now = time.monotonic()
        with self._lock:
            last = self._auth_fail_db_last.get(key, 0.0)
            if (now - last) < min_interval_s:
                return False
            self._auth_fail_db_last[key] = now
            return True

    def record_ai_latency(self, ms: float) -> None:
        with self._lock:
            self._global_ai_latencies.append(float(ms))

    def get_ai_latency_stats(self) -> Dict[str, Any]:
        with self._lock:
            vals = sorted(self._global_ai_latencies)
        n = len(vals)
        if n == 0:
            return {"p50": 0.0, "p95": 0.0, "count": 0}
        p50 = vals[int((n - 1) * 0.50)]
        p95 = vals[int((n - 1) * 0.95)]
        return {"p50": round(p50, 1), "p95": round(p95, 1), "count": n}

    def get_micro_cache(self, key: str, ttl_s: float = 10.0) -> Optional[Tuple[str, Dict[str, Any]]]:
        now = time.monotonic()
        with self._lock:
            entry = self._micro_cache.get(key)
            if entry and (now - entry[0]) < ttl_s:
                return entry[1], entry[2]
            return None

    def set_micro_cache(self, key: str, payload: Dict[str, Any]) -> str:
        raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
        etag = f'W/"{hashlib.sha256(raw).hexdigest()[:16]}"'
        with self._lock:
            self._micro_cache[key] = (time.monotonic(), etag, payload)
        return etag

    def get_camera_runtime(self, camera_id: str) -> CameraRuntimeState:
        with self._lock:
            st = self._camera_runtime.get(camera_id)
            if st is None:
                st = CameraRuntimeState()
                self._camera_runtime[camera_id] = st
            return st

    def get_heatmap(self, camera_id: str, days: int, ttl_s: float = 300.0) -> Optional[Dict[str, Any]]:
        now = time.monotonic()
        with self._lock:
            entry = self._heatmap_cache.get((camera_id, days))
            if entry and (now - entry[0]) < ttl_s:
                return entry[1]
            return None

    def set_heatmap(self, camera_id: str, days: int, data: Dict[str, Any]) -> None:
        with self._lock:
            self._heatmap_cache[(camera_id, days)] = (time.monotonic(), data)

    def invalidate(self, *scopes: str) -> None:
        with self._lock:
            targets = set(scopes) if scopes else {"faces", "cameras", "state", "events"}
            if "faces" in targets:
                self._face_index = None
                self._face_version += 1
            if "cameras" in targets:
                self._cameras_meta = None
                self._heatmap_cache.clear()
            if "state" in targets:
                self._state_meta = None
            if targets & {"faces", "cameras", "state", "events"}:
                self._micro_cache.clear()

    def get_face_index(self, db) -> CachedFaceIndex:
        from app.models import KnownFace

        now = time.monotonic()
        with self._lock:
            if (
                self._face_index is not None
                and (now - self._face_index.built_at) < self._ttl
            ):
                return self._face_index

        known_faces = db.query(KnownFace).all()
        profiles: List[Dict[str, Any]] = []
        sample_rows: List[np.ndarray] = []
        sample_profile_idx: List[int] = []
        sample_weights: List[float] = []
        centroids: List[np.ndarray] = []

        for kf in known_faces:
            vecs: List[np.ndarray] = []
            q_weights: List[float] = []
            for emb in kf.embeddings:
                try:
                    raw = json.loads(emb.embedding_json)
                    if isinstance(raw, list) and len(raw) > 0:
                        vecs.append(np.array(raw, dtype=np.float32))
                        qs = float(emb.quality_score) if emb.quality_score is not None else 75.0
                        q_weights.append(max(0.35, min(1.0, qs / 100.0)))
                except (ValueError, TypeError):
                    continue
            if not vecs:
                continue

            prof_idx = len(profiles)
            stacked = _l2_norm(np.stack(vecs, axis=0))
            w_arr = np.array(q_weights, dtype=np.float32)[:, None]
            weighted_mean = np.sum(stacked * w_arr, axis=0, keepdims=True) / max(float(np.sum(w_arr)), 1e-6)
            centroid = _l2_norm(weighted_mean)[0]
            centroids.append(centroid)

            for r, qw in zip(stacked, q_weights):
                sample_rows.append(r)
                sample_profile_idx.append(prof_idx)
                sample_weights.append(qw)

            profiles.append(
                {
                    "id": kf.id,
                    "name": kf.name,
                    "trust_level": kf.trust_level,
                    "always_allowed": kf.always_allowed,
                    "allowed_days_json": kf.allowed_days_json,
                    "allowed_start": kf.allowed_start,
                    "allowed_end": kf.allowed_end,
                    "notify_on_green": kf.notify_on_green,
                }
            )

        idx_obj = CachedFaceIndex(
            sample_matrix=np.stack(sample_rows, axis=0) if sample_rows else None,
            sample_profile_idx=np.array(sample_profile_idx, dtype=np.int32),
            sample_weights=np.array(sample_weights, dtype=np.float32),
            centroid_matrix=np.stack(centroids, axis=0) if centroids else None,
            profiles=profiles,
            built_at=time.monotonic(),
        )

        with self._lock:
            self._face_index = idx_obj
            return idx_obj


_GLOBAL_CACHE = HotCache(ttl_seconds=45.0)


def get_hot_cache() -> HotCache:
    return _GLOBAL_CACHE
