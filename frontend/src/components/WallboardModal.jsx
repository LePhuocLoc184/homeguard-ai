import React, { useState, useEffect } from 'react';
import { Minimize2, Radio, Shield, Siren, VideoOff } from 'lucide-react';
import Badge from './ui/Badge';
import HoldSosButton from './ui/HoldSosButton';
import { formatTimeVN, parseServerDate } from '../utils/datetime';

const WALLBOARD_MODE_TONE = {
  home: 'green',
  away: 'red',
  night: 'yellow',
  guest: 'peach',
  vacation: 'red',
};

export default function WallboardModal({
  open,
  onClose,
  status,
  cameras,
  recentEvents,
  sseConnected,
  onTriggerPanic,
  onClearPanic,
}) {
  const [clock, setClock] = useState(() => new Date());
  const [brokenImgUrls, setBrokenImgUrls] = useState({});

  useEffect(() => {
    if (!open) return undefined;
    const t = setInterval(() => setClock(new Date()), 1000);
    const onKey = (e) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => {
      clearInterval(t);
      window.removeEventListener('keydown', onKey);
    };
  }, [open, onClose]);

  if (!open) return null;

  const cols =
    cameras.length <= 1
      ? 'grid-cols-1'
      : cameras.length <= 2
        ? 'grid-cols-1 lg:grid-cols-2'
        : cameras.length <= 4
          ? 'grid-cols-1 md:grid-cols-2'
          : 'grid-cols-1 md:grid-cols-2 xl:grid-cols-3';

  const tickerItems = recentEvents.slice(0, 6);
  const panicUntil = parseServerDate(status?.panic_active_until);
  const panicActive = panicUntil && panicUntil.getTime() > clock.getTime();

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-[#0B0B0D] text-[#F4F4F6]">
      <header className="pt-safe flex min-h-[56px] flex-wrap items-center justify-between gap-2.5 border-b border-white/10 bg-[#121214] px-3.5 py-2 sm:px-6">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-[8px] bg-[#F4F4F6] text-[#0B0B0D]">
            <Shield className="h-4 w-4" strokeWidth={1.8} />
          </div>
          <span className="text-sm font-bold tracking-wide">HOMEGUARD WALLBOARD</span>
          <Badge tone={WALLBOARD_MODE_TONE[status?.house_mode] || 'neutral'}>
            {status?.house_mode?.toUpperCase()}
          </Badge>
          <Badge tone={sseConnected ? 'green' : 'yellow'}>
            <Radio className="h-3 w-3 animate-pulse motion-reduce:animate-none" />
            <span>{sseConnected ? 'LIVE' : 'RECONNECTING'}</span>
          </Badge>
        </div>

        <div className="flex items-center gap-3">
          {onTriggerPanic && <HoldSosButton compact onTrigger={() => onTriggerPanic('Wallboard SOS')} />}
          <div className="text-right tabular-nums">
            <div className="text-lg font-bold leading-tight text-slate-100 sm:text-xl">
              {clock.toLocaleTimeString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', hour12: false })}
            </div>
            <div className="text-[11px] text-slate-400">
              {clock.toLocaleDateString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex min-h-[42px] sm:min-h-[36px] items-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-3 py-1.5 text-xs font-medium hover:bg-white/10"
          >
            <Minimize2 className="h-3.5 w-3.5" />
            <span>Thoát (ESC)</span>
          </button>
        </div>
      </header>

      {panicActive && (
        <div className="flex flex-wrap items-center justify-center gap-3 border-b border-[#D94E2D] bg-[#D94E2D]/20 px-4 py-2 text-xs font-semibold text-[#FCA5A5]">
          <div className="flex items-center gap-2">
            <Siren className="h-4 w-4 shrink-0" />
            <span>
              TRẠNG THÁI KHẨN CẤP SOS ĐANG KÍCH HOẠT! Kiểm tra ngay camera
              {(status?.telegram_ui_hidden ?? true) ? ' và Trung tâm Thông báo.' : ' và Telegram.'}
            </span>
          </div>
          {onClearPanic && (
            <button
              type="button"
              onClick={onClearPanic}
              className="shrink-0 rounded-lg border border-[#FCA5A5]/60 bg-[#D94E2D] px-2.5 py-1 text-[11px] font-semibold text-white hover:opacity-90"
            >
              Tắt SOS (Đã an toàn)
            </button>
          )}
        </div>
      )}

      <div className={`grid flex-1 gap-3.5 overflow-y-auto p-4 ${cols}`}>
        {cameras.map((cam) => {
          const latestEv = recentEvents.find((e) => e.camera_id === cam.id);
          const hasRed =
            latestEv && !latestEv.acknowledged && (latestEv.alert_level === 'RED' || latestEv.fall_detected);
          return (
            <div
              key={cam.id}
              className={`relative aspect-video overflow-hidden rounded-2xl border bg-black ${
                hasRed ? 'border-rose-500' : 'border-white/10'
              }`}
            >
              {hasRed && (
                <div
                  aria-hidden="true"
                  className="animate-attention-ring pointer-events-none absolute inset-0 z-10 rounded-2xl border-2 border-rose-500"
                />
              )}
              {cam.last_snapshot_url && brokenImgUrls[cam.id] !== cam.last_snapshot_url ? (
                <img
                  src={cam.last_snapshot_url}
                  alt={cam.name}
                  onError={() =>
                    setBrokenImgUrls((prev) => ({
                      ...prev,
                      [cam.id]: cam.last_snapshot_url,
                    }))
                  }
                  className="h-full w-full object-cover"
                />
              ) : (
                <div className="flex h-full flex-col items-center justify-center gap-1.5 bg-[#121214] text-xs text-slate-400">
                  <VideoOff className="h-5 w-5 opacity-70" />
                  <span>{cam.name} — Chưa có ảnh mới</span>
                </div>
              )}
              <div className="absolute inset-x-0 bottom-0 flex items-center justify-between gap-2 bg-gradient-to-t from-black/90 via-black/55 to-transparent px-4 py-3">
                <div className="min-w-0">
                  <div className="truncate text-sm font-semibold">{cam.name}</div>
                  {latestEv && (
                    <div className="max-w-lg truncate text-xs text-slate-300">
                      {latestEv.ai_description || latestEv.notes}
                    </div>
                  )}
                </div>
                <Badge tone={cam.is_offline ? 'red' : 'green'}>
                  {cam.is_offline ? 'OFFLINE' : 'ONLINE'}
                </Badge>
              </div>
            </div>
          );
        })}
      </div>

      {/* Smooth Horizontal Marquee Live Alert Ticker */}
      <footer className="pb-safe flex min-h-[44px] items-center gap-3 overflow-hidden border-t border-white/10 bg-[#121214] px-4 text-xs sm:px-6">
        <span className="shrink-0 font-semibold uppercase tracking-wider text-slate-400">
          Mới nhất:
        </span>
        {tickerItems.length === 0 ? (
          <span className="text-slate-400">Chưa có sự kiện nào gần đây.</span>
        ) : (
          <div className="relative min-w-0 flex-1 overflow-hidden">
            <div className="animate-ticker flex w-max items-center gap-3">
              {[...tickerItems, ...tickerItems].map((ev, i) => (
                <div
                  key={`${ev.id}-${i}`}
                  className="flex shrink-0 items-center gap-1.5 rounded-lg border border-white/10 bg-white/5 px-2.5 py-1"
                >
                  <Badge tone={ev.alert_level === 'RED' ? 'red' : ev.alert_level === 'YELLOW' ? 'yellow' : 'green'}>
                    {ev.fall_detected ? 'TÉ NGÃ' : ev.alert_level}
                  </Badge>
                  <span className="font-medium text-slate-100">{ev.camera_name}:</span>
                  <span className="max-w-xs truncate text-slate-300">
                    {ev.ai_description || ev.notes}
                  </span>
                  <span className="tabular-nums text-slate-400">
                    ({formatTimeVN(ev.created_at)})
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </footer>
    </div>
  );
}
