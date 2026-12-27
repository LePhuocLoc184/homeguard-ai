import React, { useState, useRef, useEffect, useCallback } from 'react';
import { X, Camera, Upload, Trash2, Check, RotateCcw, Package, Flame, ArrowLeftRight } from 'lucide-react';
import { api } from '../api/client';
import Button from './ui/Button';
import Badge from './ui/Badge';

const ZONE_TYPES = [
  {
    id: 'forbidden',
    label: 'Vùng cấm (Đỏ)',
    desc: 'Báo động cao (RED) khi có người lọt vào',
    fill: 'rgba(233, 93, 58, 0.22)',
    stroke: '#E95D3A',
    tone: 'red',
  },
  {
    id: 'warning',
    label: 'Cảnh báo nhẹ (Vàng)',
    desc: 'Chú ý (YELLOW) cho sân ngoài / hành lang',
    fill: 'rgba(250, 204, 21, 0.22)',
    stroke: '#FACC15',
    tone: 'yellow',
  },
  {
    id: 'tripwire',
    label: 'Vạch ảo Tripwire (Đếm Vào/Ra)',
    desc: 'Chấm 2 điểm tạo vạch đếm hướng đi Vào / Ra (Cyan)',
    fill: 'rgba(6, 182, 212, 0.18)',
    stroke: '#06B6D4',
    tone: 'indigo',
  },
  {
    id: 'ignore',
    label: 'Bỏ qua báo nhầm (Xám)',
    desc: 'Lọc bỏ cây rung, bóng đèn, vật tĩnh lặp lại',
    fill: 'rgba(148, 163, 184, 0.26)',
    stroke: '#94A3B8',
    tone: 'neutral',
  },
  {
    id: 'privacy',
    label: 'Che mờ riêng tư (Đen/Tím)',
    desc: 'Che đen vĩnh viễn TRƯỚC khi lưu đĩa & gửi LLM',
    fill: 'rgba(15, 12, 28, 0.94)',
    stroke: '#A855F7',
    tone: 'purple',
  },
];

function heatmapColorRgba(val) {
  if (val <= 0) return null;
  if (val < 0.25) return 'rgba(52, 211, 153, 0.34)';   // #34D399
  if (val < 0.55) return 'rgba(250, 204, 21, 0.42)';   // #FACC15
  if (val < 0.8) return 'rgba(251, 176, 137, 0.50)';   // #FBB089
  return 'rgba(217, 78, 45, 0.58)';                    // #D94E2D
}

function drawCanvasArrow(ctx, x1, y1, x2, y2, color) {
  const angle = Math.atan2(y2 - y1, x2 - x1);
  const headLen = 9;
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.strokeStyle = color;
  ctx.lineWidth = 2.2;
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(x2, y2);
  ctx.lineTo(x2 - headLen * Math.cos(angle - Math.PI / 6), y2 - headLen * Math.sin(angle - Math.PI / 6));
  ctx.lineTo(x2 - headLen * Math.cos(angle + Math.PI / 6), y2 - headLen * Math.sin(angle + Math.PI / 6));
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();
}

const MODE_LABELS = [
  { id: 'home', label: 'Ở nhà' },
  { id: 'away', label: 'Vắng nhà' },
  { id: 'night', label: 'Ngủ đêm' },
];

export default function RoiEditorModal({ camera, onClose, onSaved }) {
  const [polygons, setPolygons] = useState(() =>
    (camera.roi_polygons || []).map((p) => ({
      name: p.name || 'Vùng cấm',
      zone_type: p.zone_type || 'forbidden',
      points: p.points.map(([x, y]) => [x, y]),
      active_modes: p.active_modes?.length ? p.active_modes : ['away', 'night'],
      package_watch: Boolean(p.package_watch),
      tripwire_direction: p.tripwire_direction === 'out' ? 'out' : 'in',
    }))
  );
  const [draftPoints, setDraftPoints] = useState([]);
  const [zoneName, setZoneName] = useState('Cổng chính');
  const [zoneType, setZoneType] = useState('forbidden');
  const [activeModes, setActiveModes] = useState(['away', 'night']);
  const [packageWatch, setPackageWatch] = useState(false);
  const [tripwireDirection, setTripwireDirection] = useState('in');

  const [bgUrl, setBgUrl] = useState(camera.last_snapshot_url || '');
  const [draggingIdx, setDraggingIdx] = useState(null);
  const [webcamActive, setWebcamActive] = useState(false);
  const [showHeatmap, setShowHeatmap] = useState(false);
  const [heatmapData, setHeatmapData] = useState(null);
  const [heatmapLoading, setHeatmapLoading] = useState(false);
  const [suggestedIgnoreZones, setSuggestedIgnoreZones] = useState([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const canvasRef = useRef(null);
  const imgRef = useRef(null);
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const uploadBlobRef = useRef('');

  const stopWebcam = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setWebcamActive(false);
  }, []);

  useEffect(() => () => {
    stopWebcam();
    if (uploadBlobRef.current) URL.revokeObjectURL(uploadBlobRef.current);
  }, [stopWebcam]);

  useEffect(() => {
    let active = true;
    api
      .getSuggestedIgnoreZones(camera.id, 14)
      .then((res) => {
        if (active && Array.isArray(res?.zones)) {
          setSuggestedIgnoreZones(res.zones);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [camera.id]);

  const startWebcam = async () => {
    setError('');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true });
      streamRef.current = stream;
      setWebcamActive(true);
      setTimeout(() => {
        if (videoRef.current) videoRef.current.srcObject = stream;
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
      ctx.fillStyle = '#0B0F17';
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = '#9CA3AF';
      ctx.font = '14px sans-serif';
      ctx.fillText('Chưa có ảnh nền — hãy chụp webcam hoặc tải ảnh mẫu lên', 24, h / 2);
    }

    // 7-day normalized detection heatmap overlay
    if (showHeatmap && heatmapData?.grid?.length) {
      const rows = heatmapData.rows || heatmapData.grid.length;
      const cols = heatmapData.cols || (heatmapData.grid[0]?.length || 32);
      const cellW = w / cols;
      const cellH = h / rows;
      for (let r = 0; r < rows; r += 1) {
        for (let c = 0; c < cols; c += 1) {
          const val = heatmapData.grid[r]?.[c] || 0;
          const color = heatmapColorRgba(val);
          if (!color) continue;
          ctx.fillStyle = color;
          ctx.fillRect(c * cellW, r * cellH, cellW + 0.5, cellH + 0.5);
        }
      }
    }

    polygons.forEach((poly) => {
      const zStyle = ZONE_TYPES.find((z) => z.id === poly.zone_type) || ZONE_TYPES[0];
      if (poly.zone_type === 'tripwire') {
        if (poly.points.length < 2) return;
        const p1x = poly.points[0][0] * w;
        const p1y = poly.points[0][1] * h;
        const p2x = poly.points[1][0] * w;
        const p2y = poly.points[1][1] * h;

        ctx.beginPath();
        ctx.moveTo(p1x, p1y);
        ctx.lineTo(p2x, p2y);
        ctx.strokeStyle = zStyle.stroke;
        ctx.lineWidth = 2.6;
        ctx.stroke();

        // Normal direction arrow for IN
        const mx = (p1x + p2x) / 2;
        const my = (p1y + p2y) / 2;
        const dx = p2x - p1x;
        const dy = p2y - p1y;
        const len = Math.max(Math.hypot(dx, dy), 1);
        const sign = poly.tripwire_direction === 'out' ? -1 : 1;
        const nx = (-dy / len) * 26 * sign;
        const ny = (dx / len) * 26 * sign;
        drawCanvasArrow(ctx, mx, my, mx + nx, my + ny, zStyle.stroke);

        poly.points.slice(0, 2).forEach(([nxp, nyp]) => {
          ctx.beginPath();
          ctx.arc(nxp * w, nyp * h, 5, 0, Math.PI * 2);
          ctx.fillStyle = zStyle.stroke;
          ctx.fill();
          ctx.strokeStyle = '#ffffff';
          ctx.lineWidth = 1.5;
          ctx.stroke();
        });

        ctx.fillStyle = '#ffffff';
        ctx.font = 'bold 12px sans-serif';
        ctx.fillText(
          `${poly.name} [VẠCH IN]`,
          p1x + 6,
          Math.max(p1y - 8, 16)
        );
        return;
      }

      if (poly.points.length < 3) return;
      ctx.beginPath();
      poly.points.forEach(([nx, ny], idx) => {
        const px = nx * w;
        const py = ny * h;
        if (idx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.closePath();
      ctx.fillStyle = zStyle.fill;
      ctx.fill();
      ctx.strokeStyle = zStyle.stroke;
      ctx.lineWidth = 2.2;
      ctx.stroke();

      poly.points.forEach(([nx, ny]) => {
        ctx.beginPath();
        ctx.arc(nx * w, ny * h, 5, 0, Math.PI * 2);
        ctx.fillStyle = zStyle.stroke;
        ctx.fill();
        ctx.strokeStyle = '#ffffff';
        ctx.lineWidth = 1.5;
        ctx.stroke();
      });

      const [lx, ly] = poly.points[0];
      ctx.fillStyle = '#ffffff';
      ctx.font = 'bold 12px sans-serif';
      ctx.fillText(`${poly.name} [${poly.zone_type}]`, lx * w + 6, Math.max(ly * h - 8, 16));
    });

    if (draftPoints.length > 0) {
      const dStyle = ZONE_TYPES.find((z) => z.id === zoneType) || ZONE_TYPES[0];
      ctx.beginPath();
      draftPoints.forEach(([nx, ny], idx) => {
        const px = nx * w;
        const py = ny * h;
        if (idx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.strokeStyle = dStyle.stroke;
      ctx.lineWidth = 2;
      ctx.stroke();

      if (zoneType === 'tripwire' && draftPoints.length === 2) {
        const p1x = draftPoints[0][0] * w;
        const p1y = draftPoints[0][1] * h;
        const p2x = draftPoints[1][0] * w;
        const p2y = draftPoints[1][1] * h;
        const mx = (p1x + p2x) / 2;
        const my = (p1y + p2y) / 2;
        const dx = p2x - p1x;
        const dy = p2y - p1y;
        const len = Math.max(Math.hypot(dx, dy), 1);
        const sign = tripwireDirection === 'out' ? -1 : 1;
        drawCanvasArrow(ctx, mx, my, mx + (-dy / len) * 26 * sign, my + (dx / len) * 26 * sign, dStyle.stroke);
      }

      draftPoints.forEach(([nx, ny]) => {
        ctx.beginPath();
        ctx.arc(nx * w, ny * h, 5, 0, Math.PI * 2);
        ctx.fillStyle = '#38bdf8';
        ctx.fill();
      });
    }
  }, [polygons, draftPoints, zoneType, tripwireDirection, showHeatmap, heatmapData]);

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

  const handlePointerDown = (e) => {
    if (e.button && e.button !== 0) return;
    if (e.currentTarget?.setPointerCapture) {
      try {
        e.currentTarget.setPointerCapture(e.pointerId);
      } catch {
        // ignore if unsupported
      }
    }
    const canvas = canvasRef.current;
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;

    for (let pIdx = 0; pIdx < polygons.length; pIdx++) {
      for (let vIdx = 0; vIdx < polygons[pIdx].points.length; vIdx++) {
        const [nx, ny] = polygons[pIdx].points[vIdx];
        if (Math.hypot(mx - nx * rect.width, my - ny * rect.height) <= 14) {
          setDraggingIdx({ polyIdx: pIdx, ptIdx: vIdx });
          return;
        }
      }
    }
    const pt = getNormalizedCoords(e);
    setDraftPoints((prev) => {
      if (zoneType === 'tripwire' && prev.length >= 2) {
        return [pt];
      }
      return [...prev, pt];
    });
  };

  const toggleHeatmap = async () => {
    const next = !showHeatmap;
    setShowHeatmap(next);
    if (next && !heatmapData) {
      setHeatmapLoading(true);
      try {
        const res = await api.getCameraHeatmap(camera.id, 7);
        setHeatmapData(res);
      } catch (err) {
        setError(`Không tải được heatmap: ${err.message}`);
        setShowHeatmap(false);
      } finally {
        setHeatmapLoading(false);
      }
    }
  };

  const handlePointerMove = (e) => {
    if (!draggingIdx) return;
    const [nx, ny] = getNormalizedCoords(e);
    setPolygons((prev) =>
      prev.map((poly, pIdx) => {
        if (pIdx !== draggingIdx.polyIdx) return poly;
        return {
          ...poly,
          points: poly.points.map((pt, vIdx) => (vIdx === draggingIdx.ptIdx ? [nx, ny] : pt)),
        };
      })
    );
  };

  const toggleDraftMode = (m) => {
    setActiveModes((prev) =>
      prev.includes(m) ? prev.filter((x) => x !== m) : [...prev, m]
    );
  };

  const finishDraftPolygon = () => {
    const minPts = zoneType === 'tripwire' ? 2 : 3;
    if (draftPoints.length < minPts) {
      setError(`Cần chấm ít nhất ${minPts} điểm để tạo vùng.`);
      return;
    }
    setError('');
    setPolygons((prev) => [
      ...prev,
      {
        name: zoneName.trim() || (zoneType === 'tripwire' ? `Vạch ${prev.length + 1}` : `Vùng ${prev.length + 1}`),
        zone_type: zoneType,
        points: zoneType === 'tripwire' ? draftPoints.slice(0, 2) : draftPoints,
        active_modes: activeModes.length ? activeModes : ['away', 'night'],
        package_watch: zoneType === 'tripwire' ? false : packageWatch,
        tripwire_direction: tripwireDirection,
      },
    ]);
    setDraftPoints([]);
    setZoneName(`Vùng ${polygons.length + 2}`);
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
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/85 p-0 backdrop-blur-sm sm:items-center sm:p-6">
      <div className="animate-sheet-up glass-chrome pb-safe flex max-h-[95dvh] w-full max-w-6xl flex-col overflow-hidden rounded-t-2xl border border-line bg-surface shadow-elevated sm:rounded-2xl">
        <div className="mx-auto mt-2 h-1 w-10 rounded-full bg-strong sm:hidden" />
        <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-3 sm:px-5 sm:py-3.5">
          <div className="min-w-0">
            <h3 className="truncate text-base font-bold text-ink">
              Interactive Zone Studio — {camera.name}
            </h3>
            <p className="text-xs text-muted">
              Chạm/click lên ảnh để chấm đỉnh đa giác, kéo đỉnh để tinh chỉnh. Để trống = giám sát toàn khung.
            </p>
          </div>
          <button
            type="button"
            aria-label="Đóng Zone Studio"
            onClick={() => {
              stopWebcam();
              onClose();
            }}
            className="flex h-11 w-11 sm:h-9 sm:w-9 shrink-0 items-center justify-center rounded-lg text-muted hover:bg-subtle hover:text-ink"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="grid flex-1 grid-cols-1 gap-5 overflow-y-auto overscroll-contain p-4 sm:p-5 lg:grid-cols-12">
          {/* Left Canvas */}
          <div className="lg:col-span-8 space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-[10px] border border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-subtle">
                <Upload className="h-3.5 w-3.5" />
                <span>Tải ảnh nền</span>
                <input
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) {
                      stopWebcam();
                      if (uploadBlobRef.current) URL.revokeObjectURL(uploadBlobRef.current);
                      const u = URL.createObjectURL(f);
                      uploadBlobRef.current = u;
                      setBgUrl(u);
                    }
                  }}
                />
              </label>

              {!webcamActive ? (
                <Button size="sm" variant="secondary" onClick={startWebcam}>
                  <Camera className="h-3.5 w-3.5 text-muted" />
                  <span>Chụp từ Webcam</span>
                </Button>
              ) : (
                <Button size="sm" variant="success" onClick={captureWebcamFrame}>
                  <Camera className="h-3.5 w-3.5" />
                  <span>Chụp frame này làm nền</span>
                </Button>
              )}

              {camera.last_snapshot_url && (
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    stopWebcam();
                    setBgUrl(camera.last_snapshot_url);
                  }}
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  <span>Ảnh gần nhất</span>
                </Button>
              )}

              <Button
                size="sm"
                variant={showHeatmap ? 'primary' : 'secondary'}
                disabled={heatmapLoading}
                onClick={toggleHeatmap}
              >
                <Flame className="h-3.5 w-3.5" />
                <span>
                  {heatmapLoading
                    ? 'Đang tải...'
                    : showHeatmap
                      ? 'Ẩn Heatmap 7 ngày'
                      : 'Heatmap 7 ngày'}
                </span>
              </Button>
            </div>

            {showHeatmap && heatmapData && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-subtle px-3 py-2 text-[11px]">
                <span className="text-muted tabular-nums">
                  Mật độ 7 ngày ({heatmapData.total_points} điểm phát hiện)
                </span>
                <div className="flex items-center gap-1.5">
                  <span className="text-caption">Ít</span>
                  <span className="h-2.5 w-4 rounded-sm bg-[#34D399]" />
                  <span className="h-2.5 w-4 rounded-sm bg-[#FACC15]" />
                  <span className="h-2.5 w-4 rounded-sm bg-[#FBB089]" />
                  <span className="h-2.5 w-4 rounded-sm bg-[#D94E2D]" />
                  <span className="text-caption">Cao</span>
                </div>
              </div>
            )}

            {webcamActive && (
              <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                className="max-h-56 w-full rounded-xl border border-strong bg-black object-contain"
              />
            )}

            {bgUrl && <img ref={imgRef} src={bgUrl} alt="" className="hidden" onLoad={redraw} />}

            <canvas
              ref={canvasRef}
              width={864}
              height={486}
              onPointerDown={handlePointerDown}
              onPointerMove={handlePointerMove}
              onPointerUp={() => setDraggingIdx(null)}
              onPointerCancel={() => setDraggingIdx(null)}
              className="touch-none aspect-video w-full cursor-crosshair rounded-xl border border-line bg-[#0B0B0D]"
            />
          </div>

          {/* Right Controls & Zone Rules */}
          <div className="lg:col-span-4 flex flex-col justify-between space-y-4">
            <div className="space-y-4">
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-ink">
                  1. Chọn loại vùng đang vẽ
                </label>
                <div className="grid grid-cols-1 gap-2">
                  {ZONE_TYPES.map((z) => (
                    <button
                      key={z.id}
                      type="button"
                      onClick={() => setZoneType(z.id)}
                      className={`rounded-xl border p-2.5 text-left transition ${
                        zoneType === z.id
                          ? 'border-ink bg-elevated'
                          : 'border-line bg-surface hover:border-strong'
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-semibold text-ink">{z.label}</span>
                        <span
                          className="h-2.5 w-2.5 rounded-full"
                          style={{ backgroundColor: z.stroke }}
                        />
                      </div>
                      <p className="mt-0.5 text-[11px] text-muted">{z.desc}</p>
                    </button>
                  ))}
                </div>
              </div>

              <div className="rounded-xl border border-line bg-elevated p-3 space-y-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-muted">Tên vùng</label>
                  <input
                    type="text"
                    value={zoneName}
                    onChange={(e) => setZoneName(e.target.value)}
                    className="w-full rounded-lg border border-line bg-canvas px-2.5 py-1.5 text-xs text-ink"
                  />
                </div>

                {(zoneType === 'forbidden' || zoneType === 'warning' || zoneType === 'tripwire') && (
                  <>
                    <div>
                      <label className="mb-1 block text-xs font-medium text-muted">
                        Kích hoạt ở chế độ nhà:
                      </label>
                      <div className="flex gap-1.5">
                        {MODE_LABELS.map((m) => (
                          <button
                            key={m.id}
                            type="button"
                            onClick={() => toggleDraftMode(m.id)}
                            className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
                              activeModes.includes(m.id)
                                ? 'bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)]'
                                : 'border border-line bg-surface text-muted'
                            }`}
                          >
                            {m.label}
                          </button>
                        ))}
                      </div>
                    </div>

                    {zoneType === 'tripwire' ? (
                      <div className="flex items-center justify-between gap-2 rounded-lg border border-line bg-surface px-2.5 py-1.5">
                        <span className="text-xs text-muted">Mũi tên hướng VÀO:</span>
                        <button
                          type="button"
                          onClick={() =>
                            setTripwireDirection((d) => (d === 'in' ? 'out' : 'in'))
                          }
                          className="inline-flex items-center gap-1 rounded-md border border-strong bg-subtle px-2 py-1 text-xs font-medium text-ink hover:bg-elevated"
                        >
                          <ArrowLeftRight className="h-3.5 w-3.5" />
                          <span>{tripwireDirection === 'in' ? 'Hướng mặc định (+)' : 'Đảo chiều (-)'}</span>
                        </button>
                      </div>
                    ) : (
                      <label className="flex items-center gap-2 text-xs text-ink">
                        <input
                          type="checkbox"
                          checked={packageWatch}
                          onChange={(e) => setPackageWatch(e.target.checked)}
                        />
                        <Package className="h-3.5 w-3.5 text-muted" />
                        <span>Canh hàng giao / vật để lại (Package Watch)</span>
                      </label>
                    )}
                  </>
                )}

                <div className="flex gap-2">
                  <Button
                    size="sm"
                    className="flex-1"
                    disabled={draftPoints.length < (zoneType === 'tripwire' ? 2 : 3)}
                    onClick={finishDraftPolygon}
                  >
                    <Check className="h-3.5 w-3.5" />
                    <span>
                      {zoneType === 'tripwire'
                        ? `Chốt vạch (${Math.min(draftPoints.length, 2)}/2)`
                        : `Chốt vùng (${draftPoints.length} đỉnh)`}
                    </span>
                  </Button>
                  {draftPoints.length > 0 && (
                    <Button size="sm" variant="secondary" onClick={() => setDraftPoints([])}>
                      Hủy nét
                    </Button>
                  )}
                </div>
              </div>

              {/* Saved zones list */}
              {suggestedIgnoreZones.length > 0 && (
                <div className="space-y-1.5 rounded-xl border border-[#FACC15]/60 bg-[#FEFCE8] p-2.5 text-xs text-[#854D0E] dark:bg-[#FACC15]/10 dark:text-[#FDE047]">
                  <div className="font-semibold">
                    Gợi ý vùng Ignore từ báo nhầm 14 ngày ({suggestedIgnoreZones.length})
                  </div>
                  {suggestedIgnoreZones.map((sz, sIdx) => (
                    <div
                      key={sIdx}
                      className="flex items-center justify-between gap-2 rounded-lg border border-line bg-surface px-2 py-1 text-[11px] text-ink"
                    >
                      <span className="truncate">{sz.name}</span>
                      <button
                        type="button"
                        onClick={() => {
                          setPolygons((prev) => [
                            ...prev,
                            {
                              name: sz.name,
                              zone_type: 'ignore',
                              points: sz.points,
                              active_modes: sz.active_modes || ['home', 'away', 'night'],
                              package_watch: false,
                              tripwire_direction: 'in',
                            },
                          ]);
                          setSuggestedIgnoreZones((prev) => prev.filter((_, i) => i !== sIdx));
                        }}
                        className="shrink-0 rounded-md border border-strong bg-subtle px-2 py-0.5 font-semibold text-ink hover:bg-elevated"
                      >
                        + Duyệt thêm
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-ink">
                    Danh sách vùng đã vẽ ({polygons.length})
                  </span>
                  {polygons.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        setPolygons([]);
                        setDraftPoints([]);
                      }}
                      className="text-rose-400 hover:underline"
                    >
                      Xóa hết
                    </button>
                  )}
                </div>
                <div className="max-h-40 space-y-1.5 overflow-y-auto">
                  {polygons.map((p, idx) => {
                    const zMeta = ZONE_TYPES.find((z) => z.id === p.zone_type) || ZONE_TYPES[0];
                    return (
                      <div
                        key={idx}
                        className="flex items-center justify-between rounded-lg border border-line bg-elevated px-2.5 py-1.5 text-xs"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className="font-medium text-ink truncate">{p.name}</span>
                            <Badge tone={zMeta.tone}>{p.zone_type}</Badge>
                            {p.package_watch && <Badge tone="indigo">📦</Badge>}
                          </div>
                          {(p.zone_type === 'forbidden' || p.zone_type === 'warning') && (
                            <div className="text-[10px] text-muted">
                              Modes: {(p.active_modes || []).join(', ')}
                            </div>
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() => setPolygons((prev) => prev.filter((_, i) => i !== idx))}
                          className="rounded p-1 text-muted hover:text-rose-400"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>

            {error && (
              <div className="rounded-lg border border-[#E95D3A]/45 bg-[#FEF2F2] px-3 py-2 text-xs text-[#991B1B] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5]">
                {error}
              </div>
            )}

            <div className="flex justify-end gap-2 border-t border-line pt-3">
              <Button
                variant="secondary"
                onClick={() => {
                  stopWebcam();
                  onClose();
                }}
              >
                Đóng
              </Button>
              <Button disabled={saving} onClick={handleSave}>
                {saving ? 'Đang lưu...' : 'Lưu Zone Studio'}
              </Button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
