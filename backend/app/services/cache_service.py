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
    centroid_matrix: Optional[np.ndarray]  # shape (N_profiles, 128)
    profiles: List[Dict[str, Any]]
    built_at: float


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
        centroids: List[np.ndarray] = []

        for kf in known_faces:
            vecs: List[np.ndarray] = []
            for emb in kf.embeddings:
                try:
                    raw = json.loads(emb.embedding_json)
                    if isinstance(raw, list) and len(raw) > 0:
                        vecs.append(np.array(raw, dtype=np.float32))
                except (ValueError, TypeError):
                    continue
            if not vecs:
                continue

            prof_idx = len(profiles)
            stacked = _l2_norm(np.stack(vecs, axis=0))
            centroid = _l2_norm(np.mean(stacked, axis=0, keepdims=True))[0]
            centroids.append(centroid)

            for r in stacked:
                sample_rows.append(r)
                sample_profile_idx.append(prof_idx)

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
