"""Thread-safe TTL + write-invalidated cache for hot runtime config & NumPy SFace matrix (Phase 6)."""

import json
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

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


class HotCache:
    """In-memory hot cache with instant invalidation on mutations."""

    def __init__(self, ttl_seconds: float = 30.0) -> None:
        self._ttl = ttl_seconds
        self._lock = threading.RLock()
        self._face_index: Optional[CachedFaceIndex] = None
        self._face_version: int = 0
        self._cameras_meta: Optional[Tuple[float, List[Dict[str, Any]]]] = None
        self._state_meta: Optional[Tuple[float, Dict[str, Any]]] = None

    def invalidate(self, *scopes: str) -> None:
        with self._lock:
            targets = set(scopes) if scopes else {"faces", "cameras", "state"}
            if "faces" in targets:
                self._face_index = None
                self._face_version += 1
            if "cameras" in targets:
                self._cameras_meta = None
            if "state" in targets:
                self._state_meta = None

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
