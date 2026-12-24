import React, { useState, useEffect } from 'react';
import { Minimize2, Radio, Shield } from 'lucide-react';
import Badge from './ui/Badge';
import { formatTimeVN } from '../utils/datetime';

export default function WallboardModal({
  open,
  onClose,
  status,
  cameras,
  recentEvents,
  sseConnected,
}) {
  const [clock, setClock] = useState(() => new Date());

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
      : cameras.length <= 4
        ? 'grid-cols-1 md:grid-cols-2'
        : 'grid-cols-1 md:grid-cols-2 xl:grid-cols-3';

  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-[#070A10] text-slate-100">
      <header className="flex h-14 items-center justify-between border-b border-white/10 px-5">
        <div className="flex items-center gap-3">
          <Shield className="h-5 w-5 text-sky-400" />
          <span className="text-sm font-bold tracking-wide">HOMEGUARD WALLBOARD</span>
          <Badge tone={status?.house_mode === 'away' ? 'red' : status?.house_mode === 'night' ? 'yellow' : 'green'}>
            {status?.house_mode?.toUpperCase()}
          </Badge>
          <Badge tone={sseConnected ? 'green' : 'yellow'}>
            <Radio className="h-3 w-3 animate-pulse" />
            <span>{sseConnected ? 'LIVE' : 'RECONNECTING'}</span>
          </Badge>
        </div>

        <div className="flex items-center gap-4">
          <span className="text-base font-semibold tabular-nums text-slate-200">
            {clock.toLocaleTimeString('vi-VN')} • {clock.toLocaleDateString('vi-VN')}
          </span>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/5 px-3 py-1.5 text-xs hover:bg-white/10"
          >
            <Minimize2 className="h-3.5 w-3.5" />
            <span>Thoát (ESC)</span>
          </button>
        </div>
      </header>

      <div className={`grid flex-1 gap-3 p-4 overflow-y-auto ${cols}`}>
        {cameras.map((cam) => {
          const latestEv = recentEvents.find((e) => e.camera_id === cam.id);
          const hasRed = latestEv && !latestEv.acknowledged && latestEv.alert_level === 'RED';
          return (
            <div
              key={cam.id}
              className={`relative aspect-video overflow-hidden rounded-xl border bg-black ${
                hasRed ? 'border-rose-500 ring-2 ring-rose-500/40' : 'border-white/10'
              }`}
            >
              {cam.last_snapshot_url ? (
                <img
                  src={cam.last_snapshot_url}
                  alt={cam.name}
                  className="h-full w-full object-cover"
                />
              ) : (
                <div className="flex h-full items-center justify-center text-sm text-slate-500">
                  {cam.name} — Chưa có khung hình
                </div>
              )}
              <div className="absolute inset-x-0 bottom-0 flex items-center justify-between bg-gradient-to-t from-black/85 via-black/45 to-transparent px-3.5 py-2.5">
                <div>
                  <div className="text-sm font-semibold">{cam.name}</div>
                  {latestEv && (
                    <div className="truncate max-w-md text-xs text-slate-300">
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

      {/* Bottom Live Alert Ticker */}
      <footer className="flex h-11 items-center gap-3 overflow-x-auto border-t border-white/10 bg-[#0B0F17] px-5 text-xs">
        <span className="shrink-0 font-semibold uppercase tracking-wider text-slate-400">
          Mới nhất:
        </span>
        {recentEvents.slice(0, 5).map((ev) => (
          <div key={ev.id} className="flex shrink-0 items-center gap-1.5 rounded-lg bg-white/5 px-2.5 py-1">
            <Badge tone={ev.alert_level === 'RED' ? 'red' : ev.alert_level === 'YELLOW' ? 'yellow' : 'green'}>
              {ev.fall_detected ? 'TÉ NGÃ' : ev.alert_level}
            </Badge>
            <span className="font-medium">{ev.camera_name}:</span>
            <span className="max-w-xs truncate text-slate-300">
              {ev.ai_description || ev.notes}
            </span>
            <span className="tabular-nums text-slate-400">
              ({formatTimeVN(ev.created_at)})
            </span>
          </div>
        ))}
      </footer>
    </div>
  );
}
