import React, { useState } from 'react';
import { CheckCircle2, Star, VideoOff, ZoomIn } from 'lucide-react';
import Card from './Card';
import Badge from './Badge';
import Button from './Button';
import {
  formatFriendlyEvent,
  formatFriendlyTimestamp,
  getAlertLabel,
  getSecondaryEventDetail,
} from '../../data/uiLabels';

/**
 * Shared Senior-Friendly Event Card for both `CommandCenter` and `EventTimeline` in `family` profile.
 * - Desktop/Tablet (`md:+`): clean 3-column horizontal layout with fixed-width right action stack (never stretches).
 * - Mobile (`< md`): full-width tap-to-zoom 16:10 photo + large 2-column thumb buttons (`>= 50px`).
 */
export default function FamilyEventCard({
  event,
  onZoom,
  onAck,
  onToggleStar,
  showStarAction = false,
}) {
  const [brokenSrc, setBrokenSrc] = useState('');
  const imgSrc =
    event.thumbnail_url || event.annotated_image_url || event.raw_image_url || '';

  const isCrit = event.alert_level === 'RED' || event.fall_detected;
  const isWarn = event.alert_level === 'YELLOW' && !event.fall_detected;
  const badgeTone = isCrit ? 'danger' : isWarn ? 'warn' : 'safe';
  const badgeLabel = getAlertLabel(event.alert_level, event.fall_detected, 'family');
  const timeFriendly = formatFriendlyTimestamp(event.created_at);
  const camName = event.camera_name || event.camera_id || 'Camera';
  const primarySummary = formatFriendlyEvent(event, 'family');
  const secondaryDetail = getSecondaryEventDetail(event, primarySummary);

  return (
    <Card padding="p-3.5 md:p-4" className="transition-colors hover:border-strong">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:gap-5">
        {/* Left: 16:10 Click/Tap-to-zoom Photo */}
        <div
          onClick={() => onZoom && onZoom(event)}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              onZoom && onZoom(event);
            }
          }}
          aria-label={`Xem ảnh to sự kiện từ ${camName}`}
          className="group relative aspect-[16/10] w-full shrink-0 cursor-pointer overflow-hidden rounded-xl border border-line bg-subtle md:w-52 lg:w-60"
        >
          {imgSrc && brokenSrc !== imgSrc ? (
            <>
              <img
                src={imgSrc}
                alt=""
                loading="lazy"
                onError={() => setBrokenSrc(imgSrc)}
                className="h-full w-full object-cover object-center transition-transform duration-300 ease-out-expo group-hover:scale-[1.03]"
              />
              <span className="pointer-events-none absolute right-2 bottom-2 inline-flex items-center gap-1 rounded-lg bg-black/70 px-2 py-1 text-[11px] font-medium text-white">
                <ZoomIn className="h-3 w-3" />
                <span>Xem</span>
              </span>
            </>
          ) : (
            <div className="flex h-full w-full flex-col items-center justify-center gap-1.5 text-muted">
              <VideoOff className="h-6 w-6 opacity-70" />
              <span className="text-xs">Chưa có ảnh</span>
            </div>
          )}
        </div>

        {/* Center: Status Pill + Friendly Time + Readable Summary */}
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <Badge dot tone={badgeTone}>
                {badgeLabel}
              </Badge>
              <span className="text-xs sm:text-sm font-medium text-muted tabular-nums">
                {timeFriendly} · {camName}
              </span>
            </div>

            {showStarAction && onToggleStar && (
              <button
                type="button"
                onClick={() => onToggleStar(event)}
                className={`pressable inline-flex min-h-[36px] items-center gap-1 rounded-lg border px-2.5 text-xs font-medium transition-colors md:hidden ${
                  event.is_starred
                    ? 'border-[var(--status-warn-border)] bg-[var(--status-warn-soft)] text-[var(--status-warn)]'
                    : 'border-line bg-subtle text-muted hover:text-ink'
                }`}
              >
                <Star
                  className={`h-3.5 w-3.5 ${event.is_starred ? 'fill-current' : ''}`}
                />
                <span>{event.is_starred ? 'Đã lưu' : 'Lưu lại'}</span>
              </button>
            )}
          </div>

          <p className="text-[17px] sm:text-[18px] font-semibold text-ink leading-snug">
            {primarySummary}
          </p>

          {secondaryDetail && (
            <p className="line-clamp-2 text-sm text-secondary leading-relaxed">
              {secondaryDetail}
            </p>
          )}
        </div>

        {/* Right: Compact Fixed-Width Actions (Desktop) / 2 Thumb Buttons (Mobile) */}
        <div className="grid grid-cols-2 gap-2.5 md:flex md:w-44 lg:w-48 md:shrink-0 md:flex-col md:gap-2">
          <Button
            size="lg"
            variant="primary"
            onClick={() => onZoom && onZoom(event)}
            className="min-h-[50px] md:min-h-[46px] w-full"
          >
            <ZoomIn className="h-4 w-4 shrink-0" />
            <span>Xem ảnh to</span>
          </Button>

          {event.acknowledged ? (
            <div className="flex min-h-[50px] md:min-h-[44px] w-full items-center justify-center gap-1.5 rounded-[12px] border border-[var(--status-safe-border)] bg-[var(--status-safe-soft)] px-3 text-sm font-semibold text-[var(--status-safe)]">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>Đã xem ✓</span>
            </div>
          ) : (
            <Button
              size="lg"
              variant="secondary"
              onClick={() => onAck && onAck(event)}
              className="min-h-[50px] md:min-h-[44px] w-full"
            >
              <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--status-safe)]" />
              <span>Ổn rồi</span>
            </Button>
          )}

          {showStarAction && onToggleStar && (
            <button
              type="button"
              onClick={() => onToggleStar(event)}
              className={`hidden md:inline-flex min-h-[38px] w-full items-center justify-center gap-1.5 rounded-[10px] border px-3 text-xs font-medium transition-colors ${
                event.is_starred
                  ? 'border-[var(--status-warn-border)] bg-[var(--status-warn-soft)] text-[var(--status-warn)]'
                  : 'border-line bg-surface text-muted hover:border-strong hover:text-ink'
              }`}
            >
              <Star
                className={`h-3.5 w-3.5 ${event.is_starred ? 'fill-current' : ''}`}
              />
              <span>{event.is_starred ? 'Bỏ lưu' : 'Lưu lại'}</span>
            </button>
          )}
        </div>
      </div>
    </Card>
  );
}
