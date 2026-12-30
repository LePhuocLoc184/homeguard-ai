import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  RotateCcw,
  Star,
  UserPlus,
  VideoOff,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import Badge from './Badge';
import Button from './Button';
import { formatDateTimeVN } from '../../utils/datetime';
import {
  formatFriendlyEvent,
  formatFriendlyTimestamp,
  getAlertLabel,
} from '../../data/uiLabels';

const LEVEL_TONE = { GREEN: 'green', YELLOW: 'yellow', RED: 'red' };

/**
 * Interactive Lightbox via Portal (`fixed inset-0 z-[100]`):
 * - Supports standard `{ event, pair, hasPrev, hasNext, onPrev, onNext, ... }`
 * - AND legacy `{ open, slides, index, onIndexChange }` so no caller can silently fail.
 * - Includes senior-friendly zoom (+ / - / Vừa màn), Ổn rồi / Lưu sao / Lưu ảnh & clean VideoOff fallback.
 */
export default function ImageLightbox({
  event,
  pair,
  hasPrev = false,
  hasNext = false,
  onPrev,
  onNext,
  onClose,
  burstIdx = 0,
  onSelectBurst,
  isAdmin = false,
  uiProfile = 'admin',
  evidenceZipUrl,
  onEnrollFace,
  onAck,
  onToggleStar,
  onShortcutAction,
  // Slide-mode compatibility
  open = false,
  slides = [],
  index = 0,
  onIndexChange,
}) {
  const isSlideMode = !event && Boolean(open) && Array.isArray(slides) && slides.length > 0;
  const safeSlideIdx = isSlideMode ? Math.max(0, Math.min(slides.length - 1, Number(index) || 0)) : 0;
  const activeSlide = isSlideMode ? slides[safeSlideIdx] : null;

  const activeEvent = event || (activeSlide ? {
    id: activeSlide.id || `slide-${safeSlideIdx}`,
    camera_name: activeSlide.title || 'Camera',
    created_at: activeSlide.created_at || null,
    ai_description: activeSlide.subtitle || '',
    alert_level: activeSlide.alert_level || 'GREEN',
    fall_detected: Boolean(activeSlide.fall_detected),
    acknowledged: Boolean(activeSlide.acknowledged),
    is_starred: Boolean(activeSlide.is_starred),
    _isSlide: true,
    _rawEvent: activeSlide.rawEvent || null,
  } : null);

  const effPair = pair || (activeSlide ? {
    raw: activeSlide.src || '',
    ann: activeSlide.src || '',
  } : { raw: '', ann: '' });

  const effHasPrev = event ? hasPrev : isSlideMode && safeSlideIdx > 0;
  const effHasNext = event ? hasNext : isSlideMode && safeSlideIdx < slides.length - 1;
  const effOnPrev = event
    ? onPrev
    : () => isSlideMode && onIndexChange && safeSlideIdx > 0 && onIndexChange(safeSlideIdx - 1);
  const effOnNext = event
    ? onNext
    : () => isSlideMode && onIndexChange && safeSlideIdx < slides.length - 1 && onIndexChange(safeSlideIdx + 1);

  const primarySrc = effPair.ann || effPair.raw || activeEvent?.thumbnail_url || '';
  const showSliderComparison = Boolean(
    uiProfile !== 'family' &&
      !isSlideMode &&
      effPair.raw &&
      effPair.ann &&
      effPair.raw !== effPair.ann
  );

  const [sliderPos, setSliderPos] = useState(85);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [brokenSrc, setBrokenSrc] = useState('');
  const dragRef = useRef({ active: false, startX: 0, startY: 0, baseX: 0, baseY: 0 });
  const touchRef = useRef({ swipeStartX: 0, pinchStartDist: 0, pinchStartZoom: 1 });

  useEffect(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
    setBrokenSrc('');
  }, [activeEvent?.id, burstIdx, primarySrc]);

  useEffect(() => {
    if (!activeEvent) return undefined;
    const onKey = (e) => {
      if (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target?.tagName)) return;
      if (e.key === 'Escape') onClose?.();
      else if (e.key === 'ArrowRight' && effHasNext) effOnNext?.();
      else if (e.key === 'ArrowLeft' && effHasPrev) effOnPrev?.();
      else if (e.key === ' ' && showSliderComparison) {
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
  }, [activeEvent, effHasPrev, effHasNext, effOnPrev, effOnNext, onClose, onShortcutAction, showSliderComparison]);

  if (!activeEvent) return null;

  const isFamily = uiProfile === 'family';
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
      if (dx > 60 && effHasPrev) effOnPrev?.();
      else if (dx < -60 && effHasNext) effOnNext?.();
    }
    touchRef.current.pinchStartDist = 0;
  };

  const badgeTone =
    activeEvent.alert_level === 'RED' || activeEvent.fall_detected
      ? 'danger'
      : activeEvent.alert_level === 'YELLOW'
        ? 'warn'
        : isFamily
          ? 'safe'
          : LEVEL_TONE[activeEvent.alert_level] || 'green';

  const badgeText = isFamily
    ? getAlertLabel(activeEvent.alert_level, activeEvent.fall_detected, 'family')
    : activeEvent.fall_detected
      ? 'TÉ NGÃ'
      : activeEvent.alert_level;

  const captionText = isFamily
    ? activeSlide?.subtitle || formatFriendlyEvent(activeEvent, 'family')
    : activeEvent.ai_description || activeSlide?.subtitle || '';

  const content = (
    <div
      className="no-print fixed inset-0 z-[100] flex items-end justify-center bg-black/70 p-0 backdrop-blur-sm sm:items-center sm:p-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Xem ảnh phóng to"
    >
      <div
        className="animate-sheet-up max-h-[95dvh] w-full max-w-4xl overflow-y-auto overscroll-contain rounded-t-[22px] border border-line bg-surface p-4 pb-safe shadow-elevated space-y-3.5 sm:rounded-[20px] sm:p-5"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mx-auto mb-1 h-1 w-10 rounded-full bg-strong sm:hidden" />

        {/* Header */}
        <div className="flex flex-wrap items-start justify-between gap-2.5">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-base sm:text-lg font-semibold text-ink">
                {activeEvent.camera_name || 'Camera'}
                {!isFamily && !activeEvent._isSlide ? ` (#${activeEvent.id})` : ''}
              </h3>
              <Badge dot tone={badgeTone}>{badgeText}</Badge>
              {!isFamily && activeEvent.enhanced_applied && (
                <Badge tone="neutral">Đã tăng sáng đêm</Badge>
              )}
            </div>
            {activeEvent.created_at && (
              <p className="text-xs text-muted tabular-nums">
                {isFamily
                  ? formatFriendlyTimestamp(activeEvent.created_at)
                  : `${formatDateTimeVN(activeEvent.created_at)} • Phím tắt: ←/→ • Space so sánh • Double-click zoom`}
              </p>
            )}
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng"
            className="pressable inline-flex min-h-[48px] shrink-0 items-center gap-1.5 rounded-xl border border-strong bg-subtle px-3.5 text-sm font-semibold text-ink hover:bg-hoverbg"
          >
            <X className="h-4 w-4" />
            <span>Đóng</span>
          </button>
        </div>

        {/* Zoom & Prev/Next Toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <Button
              size="sm"
              variant="secondary"
              disabled={zoom <= 1}
              onClick={() => {
                const next = Math.max(1, +(zoom - 0.5).toFixed(2));
                setZoom(next);
                if (next <= 1) setPan({ x: 0, y: 0 });
              }}
              title="Thu nhỏ (-)"
            >
              <ZoomOut className="h-4 w-4" />
              <span>-</span>
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={zoom <= 1}
              onClick={() => {
                setZoom(1);
                setPan({ x: 0, y: 0 });
              }}
              title="Vừa màn hình"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              <span>Vừa màn</span>
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={zoom >= 3}
              onClick={() => setZoom((z) => Math.min(3, +(z + 0.5).toFixed(2)))}
              title="Phóng to (+)"
            >
              <ZoomIn className="h-4 w-4" />
              <span>+</span>
            </Button>
            {zoom > 1 && (
              <span className="px-1.5 text-xs font-semibold text-accent-text tabular-nums">
                {zoom}x
              </span>
            )}
          </div>

          {(effHasPrev || effHasNext) && (
            <div className="flex items-center gap-1.5">
              <Button
                size="sm"
                variant="secondary"
                disabled={!effHasPrev}
                onClick={effOnPrev}
              >
                <ChevronLeft className="h-4 w-4" />
                <span>Trước</span>
              </Button>
              <Button
                size="sm"
                variant="secondary"
                disabled={!effHasNext}
                onClick={effOnNext}
              >
                <span>Sau</span>
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>
          )}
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
          {primarySrc && brokenSrc !== primarySrc ? (
            <div
              className="relative h-full w-full transition-transform duration-150 ease-out-expo"
              style={{
                transform: `translate3d(${pan.x}px, ${pan.y}px, 0) scale(${zoom})`,
              }}
            >
              {showSliderComparison ? (
                <>
                  <img
                    src={effPair.raw}
                    alt="Ảnh gốc"
                    draggable={false}
                    onError={() => setBrokenSrc(primarySrc)}
                    className="absolute inset-0 h-full w-full object-contain"
                  />
                  <img
                    src={effPair.ann}
                    alt="Ảnh AI"
                    draggable={false}
                    onError={() => setBrokenSrc(primarySrc)}
                    className="absolute inset-0 h-full w-full object-contain"
                    style={{ clipPath: `inset(0 ${100 - sliderPos}% 0 0)` }}
                  />
                </>
              ) : (
                <img
                  src={primarySrc}
                  alt=""
                  draggable={false}
                  onError={() => setBrokenSrc(primarySrc)}
                  className="h-full w-full object-contain"
                />
              )}
            </div>
          ) : (
            <div className="flex h-full w-full flex-col items-center justify-center gap-2 text-muted">
              <VideoOff className="h-8 w-8 opacity-75" />
              <span className="text-sm">Không tải được ảnh này</span>
            </div>
          )}

          {showSliderComparison && (
            <>
              <div
                className="pointer-events-none absolute inset-y-0 w-0.5 bg-white"
                style={{ left: `${sliderPos}%` }}
              />
              <span className="absolute left-3 bottom-3 rounded-md bg-black/75 px-2 py-0.5 text-[11px] font-medium text-white">
                Ảnh AI / Zone
              </span>
            </>
          )}

          {zoom > 1 && (
            <span className="absolute right-3 bottom-3 rounded-md bg-black/75 px-2.5 py-1 text-[11px] font-medium text-white">
              {zoom}x • Kéo để soi chi tiết
            </span>
          )}
        </div>

        {showSliderComparison && (
          <div className="flex items-center gap-3 text-xs">
            <span className="text-muted">Ảnh gốc</span>
            <input
              type="range"
              min="0"
              max="100"
              value={sliderPos}
              onChange={(e) => setSliderPos(Number(e.target.value))}
              className="flex-1 accent-[#4F46E5]"
            />
            <span className="text-muted">Ảnh AI</span>
          </div>
        )}

        {!isFamily && activeEvent.burst_frames?.length > 1 && onSelectBurst && (
          <div className="flex gap-2 overflow-x-auto pb-1">
            {activeEvent.burst_frames.map((fr, i) => (
              <button
                key={i}
                type="button"
                onClick={() => onSelectBurst(i)}
                className={`shrink-0 overflow-hidden rounded-lg border-2 transition-opacity ${
                  burstIdx === i ? 'border-accent' : 'border-transparent opacity-60 hover:opacity-100'
                }`}
              >
                <img
                  src={fr.thumbnail_url || fr.annotated_image_url}
                  alt=""
                  className="h-14 w-24 object-cover"
                />
              </button>
            ))}
          </div>
        )}

        {!isFamily && activeEvent.vehicle_crop_url && (
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-subtle p-3 text-xs">
            <img
              src={activeEvent.vehicle_crop_url}
              alt=""
              className="h-16 w-28 rounded-lg object-cover bg-black"
            />
            <div>
              <div className="font-semibold text-ink">
                Phương tiện phát hiện {activeEvent.plate_hint ? `• ${activeEvent.plate_hint}` : ''}
              </div>
              <div className="text-muted">
                {activeEvent.vehicle_info_vi || 'Ảnh cắt phóng to phương tiện để đối chiếu.'}
              </div>
            </div>
          </div>
        )}

        {/* Vietnamese Summary & Actions Footer */}
        <div className="space-y-3 border-t border-line pt-3">
          {captionText && (
            <p className="text-sm sm:text-base font-medium text-ink leading-relaxed">
              {captionText}
            </p>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {onAck && !activeEvent._isSlide && !activeEvent._isCameraPreview && (
                <Button
                  size="sm"
                  variant={activeEvent.acknowledged ? 'subtle' : 'success'}
                  disabled={activeEvent.acknowledged}
                  onClick={() => onAck(activeEvent)}
                >
                  <CheckCircle2 className="h-4 w-4" />
                  <span>{activeEvent.acknowledged ? 'Đã yên tâm' : 'Ổn rồi'}</span>
                </Button>
              )}

              {onToggleStar && !activeEvent._isSlide && !activeEvent._isCameraPreview && (
                <Button
                  size="sm"
                  variant={activeEvent.is_starred ? 'subtle' : 'secondary'}
                  onClick={() => onToggleStar(activeEvent)}
                >
                  <Star
                    className={`h-4 w-4 ${activeEvent.is_starred ? 'fill-amber-400 text-amber-400' : ''}`}
                  />
                  <span>{activeEvent.is_starred ? 'Đã lưu' : 'Lưu sao'}</span>
                </Button>
              )}

              {primarySrc && (
                <a
                  href={primarySrc}
                  download={`homeguard_${activeEvent.id || 'snapshot'}.jpg`}
                  className="pressable inline-flex min-h-[44px] sm:min-h-[36px] items-center gap-1.5 rounded-[10px] border border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-subtle"
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>Lưu ảnh</span>
                </a>
              )}

              {!isFamily && evidenceZipUrl && (
                <a
                  href={evidenceZipUrl}
                  className="pressable inline-flex min-h-[36px] items-center gap-1.5 rounded-[10px] border border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-subtle"
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>Tải gói (.zip)</span>
                </a>
              )}

              {!isFamily && isAdmin && activeEvent.person_count > 0 && onEnrollFace && (
                <Button size="sm" variant="secondary" onClick={onEnrollFace}>
                  <UserPlus className="h-3.5 w-3.5" />
                  <span>Thêm mặt này vào danh bạ</span>
                </Button>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );

  if (typeof document !== 'undefined' && document.body) {
    return createPortal(content, document.body);
  }
  return content;
}
