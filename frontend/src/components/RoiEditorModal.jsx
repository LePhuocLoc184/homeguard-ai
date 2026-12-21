import React, { useState, useRef, useEffect, useCallback } from 'react';
import { X, Camera, Upload, Trash2, Check, RotateCcw } from 'lucide-react';
import { api } from '../api/client';

export default function RoiEditorModal({ camera, onClose, onSaved }) {
  const [polygons, setPolygons] = useState(() =>
    (camera.roi_polygons || []).map((p) => ({
      name: p.name || 'Vùng cấm',
      points: p.points.map(([x, y]) => [x, y]),
    }))
  );
  const [draftPoints, setDraftPoints] = useState([]);
  const [zoneName, setZoneName] = useState('Vùng cấm 1');
  const [bgUrl, setBgUrl] = useState(camera.last_snapshot_url || '');
  const [draggingIdx, setDraggingIdx] = useState(null); // { polyIdx, ptIdx }
  const [webcamActive, setWebcamActive] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const canvasRef = useRef(null);
  const imgRef = useRef(null);
  const videoRef = useRef(null);
  const streamRef = useRef(null);

  const stopWebcam = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setWebcamActive(false);
  }, []);

  useEffect(() => {
    return () => stopWebcam();
  }, [stopWebcam]);

  const startWebcam = async () => {
    setError('');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true });
      streamRef.current = stream;
      setWebcamActive(true);
      setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
        }
      }, 50);
    } catch (err) {
      setError(`Không thể mở webcam: ${err.message}`);
    }
  };

  const captureWebcamFrame = () => {
    const video = videoRef.current;
    if (!video || video.videoWidth === 0) return;
    const temp = document.createElement('canvas');
    temp.width = video.videoWidth;
    temp.height = video.videoHeight;
    temp.getContext('2d').drawImage(video, 0, 0);
    setBgUrl(temp.toDataURL('image/jpeg', 0.9));
    stopWebcam();
  };

  const handleUploadBg = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    stopWebcam();
    setBgUrl(URL.createObjectURL(file));
  };

  const redraw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const w = canvas.width;
    const h = canvas.height;

    ctx.clearRect(0, 0, w, h);
    if (imgRef.current && imgRef.current.complete && imgRef.current.naturalWidth > 0) {
      ctx.drawImage(imgRef.current, 0, 0, w, h);
    } else {
      ctx.fillStyle = '#0f172a';
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = '#64748b';
      ctx.font = '14px sans-serif';
      ctx.fillText('Chưa có ảnh nền — hãy chụp webcam hoặc tải ảnh lên', 24, h / 2);
    }

    // Draw saved polygons
    polygons.forEach((poly) => {
      if (poly.points.length < 3) return;
      ctx.beginPath();
      poly.points.forEach(([nx, ny], idx) => {
        const px = nx * w;
        const py = ny * h;
        if (idx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.closePath();
      ctx.fillStyle = 'rgba(239, 68, 68, 0.22)';
      ctx.fill();
      ctx.strokeStyle = '#f97316';
      ctx.lineWidth = 2;
      ctx.stroke();

      poly.points.forEach(([nx, ny]) => {
        ctx.beginPath();
        ctx.arc(nx * w, ny * h, 5, 0, Math.PI * 2);
        ctx.fillStyle = '#fb923c';
        ctx.fill();
        ctx.strokeStyle = '#fff';
        ctx.lineWidth = 1.5;
        ctx.stroke();
      });

      const [lx, ly] = poly.points[0];
      ctx.fillStyle = '#fed7aa';
      ctx.font = 'bold 13px sans-serif';
      ctx.fillText(poly.name, lx * w + 6, Math.max(ly * h - 8, 16));
    });

    // Draw current draft polygon
    if (draftPoints.length > 0) {
      ctx.beginPath();
      draftPoints.forEach(([nx, ny], idx) => {
        const px = nx * w;
        const py = ny * h;
        if (idx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.strokeStyle = '#38bdf8';
      ctx.lineWidth = 2;
      ctx.stroke();

      draftPoints.forEach(([nx, ny]) => {
        ctx.beginPath();
        ctx.arc(nx * w, ny * h, 5, 0, Math.PI * 2);
        ctx.fillStyle = '#38bdf8';
        ctx.fill();
      });
    }
  }, [polygons, draftPoints]);

  useEffect(() => {
    redraw();
  }, [redraw, bgUrl]);

  const getNormalizedCoords = (e) => {
    const canvas = canvasRef.current;
    const rect = canvas.getBoundingClientRect();
    const nx = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    const ny = Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height));
    return [Number(nx.toFixed(4)), Number(ny.toFixed(4))];
  };

  const handleMouseDown = (e) => {
    const canvas = canvasRef.current;
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;

    // Check if clicking near an existing vertex to drag
    for (let pIdx = 0; pIdx < polygons.length; pIdx++) {
      for (let vIdx = 0; vIdx < polygons[pIdx].points.length; vIdx++) {
        const [nx, ny] = polygons[pIdx].points[vIdx];
        const vx = nx * rect.width;
        const vy = ny * rect.height;
        if (Math.hypot(mx - vx, my - vy) <= 10) {
          setDraggingIdx({ polyIdx: pIdx, ptIdx: vIdx });
          return;
        }
      }
    }

    const pt = getNormalizedCoords(e);
    setDraftPoints((prev) => [...prev, pt]);
  };

  const handleMouseMove = (e) => {
    if (!draggingIdx) return;
    const [nx, ny] = getNormalizedCoords(e);
    setPolygons((prev) =>
      prev.map((poly, pIdx) => {
        if (pIdx !== draggingIdx.polyIdx) return poly;
        const nextPts = poly.points.map((pt, vIdx) =>
          vIdx === draggingIdx.ptIdx ? [nx, ny] : pt
        );
        return { ...poly, points: nextPts };
      })
    );
  };

  const handleMouseUp = () => {
    setDraggingIdx(null);
  };

  const finishDraftPolygon = () => {
    if (draftPoints.length < 3) {
      setError('Một vùng ROI cần ít nhất 3 đỉnh.');
      return;
    }
    setError('');
    setPolygons((prev) => [
      ...prev,
      { name: zoneName.trim() || `Vùng ${prev.length + 1}`, points: draftPoints },
    ]);
    setDraftPoints([]);
    setZoneName(`Vùng cấm ${polygons.length + 2}`);
  };

  const handleSave = async () => {
    setSaving(true);
    setError('');
    try {
      await api.updateCameraRoi(camera.id, polygons);
      stopWebcam();
      await onSaved();
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4">
      <div className="max-h-[95vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-slate-700 bg-slate-900 p-4 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-base font-semibold text-white">
              Cấu hình vùng cấm (ROI) — {camera.name}
            </h3>
            <p className="text-xs text-slate-400">
              Click để chấm đỉnh đa giác, kéo đỉnh để chỉnh sửa. Để trống = giám sát toàn khung hình.
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              stopWebcam();
              onClose();
            }}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700">
            <Upload className="h-3.5 w-3.5" />
            <span>Tải ảnh mẫu</span>
            <input type="file" accept="image/*" className="hidden" onChange={handleUploadBg} />
          </label>

          {!webcamActive ? (
            <button
              type="button"
              onClick={startWebcam}
              className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 text-xs font-medium text-indigo-300 hover:bg-indigo-500/25"
            >
              <Camera className="h-3.5 w-3.5" />
              <span>Chụp từ Webcam</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={captureWebcamFrame}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
            >
              <Camera className="h-3.5 w-3.5" />
              <span>Chụp frame này làm nền</span>
            </button>
          )}

          {camera.last_snapshot_url && (
            <button
              type="button"
              onClick={() => {
                stopWebcam();
                setBgUrl(camera.last_snapshot_url);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span>Ảnh gần nhất</span>
            </button>
          )}
        </div>

        {webcamActive && (
          <video
            ref={videoRef}
            autoPlay
            playsInline
            muted
            className="max-h-64 w-full rounded-xl border border-indigo-500/40 bg-black object-contain"
          />
        )}

        {bgUrl && (
          <img
            ref={imgRef}
            src={bgUrl}
            alt="ROI background"
            className="hidden"
            onLoad={redraw}
          />
        )}

        <canvas
          ref={canvasRef}
          width={800}
          height={450}
          onMouseDown={handleMouseDown}
          onMouseMove={handleMouseMove}
          onMouseUp={handleMouseUp}
          className="w-full cursor-crosshair rounded-xl border border-slate-700 bg-slate-950"
        />

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={zoneName}
              onChange={(e) => setZoneName(e.target.value)}
              placeholder="Tên vùng..."
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
            <button
              type="button"
              onClick={finishDraftPolygon}
              disabled={draftPoints.length < 3}
              className="inline-flex items-center gap-1 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-40"
            >
              <Check className="h-3.5 w-3.5" />
              <span>Chốt vùng ({draftPoints.length} đỉnh)</span>
            </button>
            {draftPoints.length > 0 && (
              <button
                type="button"
                onClick={() => setDraftPoints([])}
                className="rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
              >
                Hủy nét đang vẽ
              </button>
            )}
          </div>

          <button
            type="button"
            onClick={() => {
              setPolygons([]);
              setDraftPoints([]);
            }}
            className="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-1.5 text-xs text-rose-300 hover:bg-rose-500/20"
          >
            <Trash2 className="h-3.5 w-3.5" />
            <span>Xóa tất cả vùng</span>
          </button>
        </div>

        {polygons.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {polygons.map((poly, idx) => (
              <span
                key={idx}
                className="inline-flex items-center gap-1.5 rounded-full border border-orange-500/30 bg-orange-500/10 px-2.5 py-1 text-xs text-orange-200"
              >
                {poly.name} ({poly.points.length} đỉnh)
                <button
                  type="button"
                  onClick={() =>
                    setPolygons((prev) => prev.filter((_, i) => i !== idx))
                  }
                  className="text-orange-300 hover:text-white"
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        )}

        {error && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}

        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={() => {
              stopWebcam();
              onClose();
            }}
            className="rounded-xl border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
          >
            Đóng
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={handleSave}
            className="rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            {saving ? 'Đang lưu...' : 'Lưu cấu hình ROI'}
          </button>
        </div>
      </div>
    </div>
  );
}
