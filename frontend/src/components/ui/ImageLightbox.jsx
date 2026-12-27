import React, { useEffect, useRef, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Download,
  RotateCcw,
  UserPlus,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import Badge from './Badge';
import Button from './Button';
import { formatDateTimeVN } from '../../utils/datetime';

const LEVEL_TONE = { GREEN: 'green', YELLOW: 'yellow', RED: 'red' };

/**
 * Interactive event image Lightbox with Before/After slider, zoom/pan, and keyboard navigation.
 */
export default function ImageLightbox({
  event,
  pair,
  hasPrev,
  hasNext,
  onPrev,
  onNext,
  onClose,
  burstIdx,
  onSelectBurst,
  isAdmin,
  evidenceZipUrl,
  onEnrollFace,
  onShortcutAction,
}) {
  const [sliderPos, setSliderPos] = useState(85);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const dragRef = useRef({ active: false, startX: 0, startY: 0, baseX: 0, baseY: 0 });
  const touchRef = useRef({ swipeStartX: 0, pinchStartDist: 0, pinchStartZoom: 1 });

  useEffect(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  }, [event?.id, burstIdx]);

  useEffect(() => {
    if (!event) return undefined;
    const onKey = (e) => {
      if (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target?.tagName)) return;
      if (e.key === 'Escape') onClose();
      else if (e.key === 'ArrowRight' && hasNext) onNext();
      else if (e.key === 'ArrowLeft' && hasPrev) onPrev();
      else if (e.key === ' ') {
        e.preventDefault();
        setSliderPos((p) => (p > 50 ? 0 : 100));
      } else if (e.key === '+' || e.key === '=') {
        setZoom((z) => Math.min(3, +(z + 0.5).toFixed(2)));
      } else if (e.key === '-') {
        setZoom((z) => {
          const next = Math.max(1, +(z - 0.5).toFixed(2));
          if (next === 1) setPan({ x: 0, y: 0 });
          return next;
        });
      } else if (onShortcutAction && ['a', 's', 'f'].includes(e.key.toLowerCase())) {
        onShortcutAction(e.key.toLowerCase());
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [event, hasPrev, hasNext, onPrev, onNext, onClose, onShortcutAction]);

  if (!event) return null;

  const toggleDoubleZoom = () => {
    if (zoom > 1.05) {
      setZoom(1);
      setPan({ x: 0, y: 0 });
    } else {
      setZoom(2);
    }
  };

  const handlePointerDown = (e) => {
    if (zoom <= 1) return;
    dragRef.current = {
      active: true,
      startX: e.clientX,
      startY: e.clientY,
      baseX: pan.x,
      baseY: pan.y,
    };
  };

  const handlePointerMove = (e) => {
    if (!dragRef.current.active) return;
    setPan({
      x: dragRef.current.baseX + (e.clientX - dragRef.current.startX),
      y: dragRef.current.baseY + (e.clientY - dragRef.current.startY),
    });
  };

  const handlePointerUp = () => {
    dragRef.current.active = false;
  };

  const getTouchDist = (t1, t2) => Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);

  const handleTouchStart = (e) => {
    if (e.touches.length === 2) {
      touchRef.current.pinchStartDist = getTouchDist(e.touches[0], e.touches[1]);
      touchRef.current.pinchStartZoom = zoom;
    } else if (e.touches.length === 1) {
      touchRef.current.swipeStartX = e.touches[0].clientX;
    }
  };

  const handleTouchMove = (e) => {
    if (e.touches.length === 2 && touchRef.current.pinchStartDist > 0) {
      const dist = getTouchDist(e.touches[0], e.touches[1]);
      const nextZoom = Math.min(
        3,
        Math.max(1, +(touchRef.current.pinchStartZoom * (dist / touchRef.current.pinchStartDist)).toFixed(2))
      );
      setZoom(nextZoom);
      if (nextZoom <= 1) setPan({ x: 0, y: 0 });
    }
  };

  const handleTouchEnd = (e) => {
    if (zoom <= 1 && e.changedTouches.length === 1) {
      const dx = e.changedTouches[0].clientX - touchRef.current.swipeStartX;
      if (dx > 60 && hasPrev) onPrev();
      else if (dx < -60 && hasNext) onNext();
    }
    touchRef.current.pinchStartDist = 0;
  };

  return (
    <div
      className="no-print fixed inset-0 z-50 flex items-end justify-center bg-black/60 p-0 backdrop-blur-sm sm:items-center sm:p-4"
      onClick={onClose}
    >
      <div
        className="animate-sheet-up max-h-[95dvh] w-full max-w-4xl overflow-y-auto overscroll-contain rounded-t-[20px] border border-line bg-surface p-4 pb-safe shadow-elevated space-y-3.5 sm:rounded-[20px] sm:p-5"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mx-auto mb-1 h-1 w-10 rounded-full bg-strong sm:hidden" />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-base font-semibold text-ink">
                {event.camera_name} (#{event.id})
              </h3>
              <Badge tone={LEVEL_TONE[event.alert_level] || 'green'}>
                {event.fall_detected ? 'TÉ NGÃ' : event.alert_level}
              </Badge>
              {event.enhanced_applied && <Badge tone="neutral">Đã tăng sáng đêm</Badge>}
            </div>
            <p className="mt-0.5 text-[11px] text-muted tabular-nums">
              {formatDateTimeVN(event.created_at)} • Phím tắt: ←/→ chuyển • Space so sánh • Double-click zoom • A/S/F
            </p>
          </div>

          <div className="flex items-center gap-1">
            <Button
              size="xs"
              variant="secondary"
              onClick={() => setZoom((z) => Math.min(3, +(z + 0.5).toFixed(2)))}
              title="Phóng to (+)"
            >
              <ZoomIn className="h-3.5 w-3.5" />
            </Button>
            <Button
              size="xs"
              variant="secondary"
              disabled={zoom <= 1}
              onClick={() => {
                setZoom(1);
                setPan({ x: 0, y: 0 });
              }}
              title="Đặt lại zoom"
            >
              {zoom > 1 ? <RotateCcw className="h-3.5 w-3.5" /> : <ZoomOut className="h-3.5 w-3.5" />}
            </Button>
            <Button size="xs" variant="secondary" disabled={!hasPrev} onClick={onPrev} aria-label="Sự kiện trước">
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <Button size="xs" variant="secondary" disabled={!hasNext} onClick={onNext} aria-label="Sự kiện sau">
              <ChevronRight className="h-4 w-4" />
            </Button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Đóng"
              className="flex h-10 w-10 sm:h-8 sm:w-8 items-center justify-center rounded-lg text-muted hover:bg-subtle hover:text-ink"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Interactive Stage */}
        <div
          onDoubleClick={toggleDoubleZoom}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerLeave={handlePointerUp}
          onTouchStart={handleTouchStart}
          onTouchMove={handleTouchMove}
          onTouchEnd={handleTouchEnd}
          className={`relative aspect-video w-full overflow-hidden rounded-xl border border-line bg-[#0B0B0D] select-none ${
            zoom > 1 ? 'cursor-grab active:cursor-grabbing touch-none' : 'cursor-zoom-in'
          }`}
        >
          <div
            className="relative h-full w-full transition-transform duration-150 ease-out-expo"
            style={{
              transform: `translate3d(${pan.x}px, ${pan.y}px, 0) scale(${zoom})`,
            }}
          >
            <img
              src={pair.raw}
              alt="Ảnh gốc"
              draggable={false}
              className="absolute inset-0 h-full w-full object-contain"
            />
            <img
              src={pair.ann}
              alt="Ảnh AI"
              draggable={false}
              className="absolute inset-0 h-full w-full object-contain"
              style={{ clipPath: `inset(0 ${100 - sliderPos}% 0 0)` }}
            />
          </div>

          <div
            className="pointer-events-none absolute inset-y-0 w-0.5 bg-white"
            style={{ left: `${sliderPos}%` }}
          />
          <span className="absolute left-3 bottom-3 rounded-md bg-black/75 px-2 py-0.5 text-[11px] font-medium text-white">
            Ảnh AI / Zone
          </span>
          <span className="absolute right-3 bottom-3 rounded-md bg-black/75 px-2 py-0.5 text-[11px] font-medium text-slate-200">
            {zoom > 1 ? `${zoom}x • Kéo để soi` : 'Ảnh gốc'}
          </span>
        </div>

        <div className="flex items-center gap-3 text-xs">
          <span className="text-muted">Ảnh gốc</span>
          <input
            type="range"
            min="0"
            max="100"
            value={sliderPos}
            onChange={(e) => setSliderPos(Number(e.target.value))}
            className="flex-1 accent-[#111827] dark:accent-[#F4F4F6]"
          />
          <span className="text-muted">Ảnh AI</span>
        </div>

        {event.burst_frames?.length > 1 && (
          <div className="flex gap-2 overflow-x-auto pb-1">
            {event.burst_frames.map((fr, i) => (
              <button
                key={i}
                type="button"
                onClick={() => onSelectBurst(i)}
                className={`shrink-0 overflow-hidden rounded-lg border-2 transition-opacity ${
                  burstIdx === i ? 'border-ink' : 'border-transparent opacity-60 hover:opacity-100'
                }`}
              >
                <img
                  src={fr.thumbnail_url || fr.annotated_image_url}
                  alt={`Khung ${i + 1}`}
                  className="h-14 w-24 object-cover"
                />
              </button>
            ))}
          </div>
        )}

        {event.vehicle_crop_url && (
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-subtle p-3 text-xs">
            <img
              src={event.vehicle_crop_url}
              alt="Vehicle crop"
              className="h-16 w-28 rounded-lg object-cover bg-black"
            />
            <div>
              <div className="font-semibold text-ink">
                Phương tiện phát hiện {event.plate_hint ? `• ${event.plate_hint}` : ''}
              </div>
              <div className="text-muted">
                {event.vehicle_info_vi || 'Ảnh cắt phóng to phương tiện để đối chiếu.'}
              </div>
            </div>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
          <div className="flex flex-wrap gap-2">
            <a
              href={evidenceZipUrl}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-[10px] border border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-subtle"
            >
              <Download className="h-3.5 w-3.5" />
              <span>Tải gói bằng chứng (.zip)</span>
            </a>
            {isAdmin && event.person_count > 0 && (
              <Button size="sm" variant="secondary" onClick={onEnrollFace}>
                <UserPlus className="h-3.5 w-3.5" />
                <span>Thêm mặt này vào danh bạ</span>
              </Button>
            )}
          </div>

          <Button size="sm" variant="secondary" onClick={onClose}>
            Đóng
          </Button>
        </div>
      </div>
    </div>
  );
}
