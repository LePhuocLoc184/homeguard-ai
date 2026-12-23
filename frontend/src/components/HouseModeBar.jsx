import React from 'react';
import { Home, ShieldAlert, Moon } from 'lucide-react';

const MODES = [
  {
    id: 'home',
    label: 'Ở nhà',
    sub: 'Ghi nhận GREEN, tắt báo Telegram',
    icon: Home,
    activeClass: 'border-emerald-500 bg-emerald-500/15 text-emerald-500 dark:text-emerald-300',
  },
  {
    id: 'away',
    label: 'Vắng nhà',
    sub: 'Phát hiện người → Cảnh báo RED',
    icon: ShieldAlert,
    activeClass: 'border-rose-500 bg-rose-500/15 text-rose-500 dark:text-rose-300',
  },
  {
    id: 'night',
    label: 'Ngủ đêm',
    sub: 'Phát hiện người → Cảnh báo YELLOW',
    icon: Moon,
    activeClass: 'border-amber-500 bg-amber-500/15 text-amber-500 dark:text-amber-300',
  },
];

export default function HouseModeBar({ currentMode, onChangeMode, updating }) {
  return (
    <section className="glass-panel rounded-2xl p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">
            Chế độ bảo vệ nhà
          </h2>
          <p className="text-xs text-muted">
            Chế độ hiện tại quyết định mức cảnh báo và việc gửi thông báo Telegram.
          </p>
        </div>
        {updating && <span className="text-xs text-indigo-400">Đang cập nhật...</span>}
      </div>

      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
        {MODES.map((mode) => {
          const Icon = mode.icon;
          const isActive = currentMode === mode.id;
          return (
            <button
              key={mode.id}
              type="button"
              disabled={updating}
              onClick={() => onChangeMode(mode.id)}
              className={`flex items-center gap-3 rounded-xl border p-3 text-left transition ${
                isActive
                  ? mode.activeClass
                  : 'border-line bg-elevated/70 text-ink hover:border-indigo-500/40'
              }`}
            >
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-canvas/70">
                <Icon className="h-5 w-5" />
              </div>
              <div>
                <div className="text-sm font-semibold">{mode.label}</div>
                <div className="text-xs opacity-80">{mode.sub}</div>
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}
