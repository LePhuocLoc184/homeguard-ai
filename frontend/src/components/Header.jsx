import React from 'react';
import {
  ShieldCheck,
  Camera,
  History,
  FlaskConical,
  Users,
  CalendarClock,
} from 'lucide-react';

const TABS = [
  { id: 'simulator', label: 'Simulator', icon: FlaskConical },
  { id: 'cameras', label: 'Camera & ROI', icon: Camera },
  { id: 'faces', label: 'Khuôn mặt', icon: Users },
  { id: 'schedules', label: 'Lịch tự động', icon: CalendarClock },
  { id: 'timeline', label: 'Sự kiện', icon: History },
];

export default function Header({ status, activeTab, onTabChange }) {
  return (
    <header className="sticky top-0 z-30 border-b border-slate-800 bg-slate-950/90 backdrop-blur">
      <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600/20 text-indigo-400 ring-1 ring-indigo-500/30">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-semibold tracking-tight text-white sm:text-lg">
                HomeGuard AI
              </h1>
              <p className="text-xs text-slate-400">
                Phase 2 • ROI, Face ID & Health Check
              </p>
            </div>
          </div>

          {status && (
            <div className="flex items-center gap-1.5 lg:hidden">
              <span className="rounded-full bg-slate-800 px-2 py-0.5 text-xs text-slate-300">
                {status.active_cameras}/{status.total_cameras} Cam
              </span>
            </div>
          )}
        </div>

        <nav className="flex items-center gap-1 overflow-x-auto pb-0.5 lg:pb-0">
          {TABS.map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => onTabChange(tab.id)}
                className={`flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                  active
                    ? 'bg-indigo-600 text-white shadow-sm shadow-indigo-500/20'
                    : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                }`}
              >
                <Icon className="h-4 w-4" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>

        {status && (
          <div className="hidden items-center gap-2 text-xs xl:flex">
            <span className="rounded-full border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-300">
              Cam: {status.active_cameras}/{status.total_cameras}
              {status.offline_cameras > 0 ? ` (${status.offline_cameras} offline)` : ''}
            </span>
            <span
              className={`rounded-full px-2.5 py-1 ${
                status.face_models_ready
                  ? 'border border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                  : 'border border-amber-500/30 bg-amber-500/10 text-amber-300'
              }`}
            >
              {status.face_models_ready ? 'Face AI Ready' : 'Face AI Missing'}
            </span>
            <span
              className={`rounded-full px-2.5 py-1 ${
                status.telegram_configured
                  ? 'border border-sky-500/30 bg-sky-500/10 text-sky-300'
                  : 'border border-slate-700 bg-slate-900 text-slate-400'
              }`}
            >
              {status.telegram_configured ? 'Telegram ON' : 'Console Only'}
            </span>
          </div>
        )}
      </div>
    </header>
  );
}
