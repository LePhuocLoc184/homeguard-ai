import React from 'react';
import { CheckCircle2, AlertTriangle, Info, Undo2, X } from 'lucide-react';

const ICONS = {
  success: CheckCircle2,
  error: AlertTriangle,
  info: Info,
};

const STYLES = {
  success: 'border-[var(--status-safe-border)] bg-[#065F46] text-white',
  error: 'border-[var(--status-danger-border)] bg-[#991B1B] text-white',
  info: 'border-strong bg-[#111827] text-white dark:bg-[#1A1A1F]',
};

const PROGRESS_COLORS = {
  success: 'bg-[#4ADE80]',
  error: 'bg-[#FBBF24]',
  info: 'bg-[#818CF8]',
};

export default function ToastContainer({ toasts, onDismiss }) {
  if (!toasts.length) return null;
  return (
    <div className="no-print fixed bottom-[calc(4.75rem+env(safe-area-inset-bottom))] right-3 z-50 flex w-80 max-w-[calc(100vw-1.5rem)] flex-col gap-2 md:bottom-5 md:right-4">
      {toasts.map((t) => {
        const Icon = ICONS[t.type] || Info;
        const duration = t.durationMs || 4500;
        return (
          <div
            key={t.id}
            style={{ '--toast-duration': `${duration}ms` }}
            className={`animate-toast-in relative overflow-hidden rounded-xl border px-3.5 py-2.5 text-xs shadow-elevated ${
              STYLES[t.type] || STYLES.info
            }`}
          >
            <div className="flex items-start gap-2.5">
              <Icon className="mt-0.5 h-4 w-4 shrink-0" />
              <div className="min-w-0 flex-1 space-y-1.5">
                <div className="leading-relaxed">{t.message}</div>
                {t.actionLabel && t.onAction && (
                  <button
                    type="button"
                    onClick={() => {
                      t.onAction();
                      onDismiss(t.id);
                    }}
                    className="pressable inline-flex items-center gap-1 rounded-md bg-white/15 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-white/25"
                  >
                    <Undo2 className="h-3 w-3" />
                    <span>{t.actionLabel}</span>
                  </button>
                )}
              </div>
              <button
                type="button"
                onClick={() => onDismiss(t.id)}
                aria-label="Đóng thông báo"
                className="pressable inline-flex min-h-[34px] shrink-0 items-center gap-1 rounded-lg bg-white/10 px-2.5 text-[11px] font-semibold text-white/95 hover:bg-white/20"
              >
                <X className="h-3.5 w-3.5" />
                <span>Đóng</span>
              </button>
            </div>
            <div
              className={`animate-progress-shrink absolute inset-x-0 bottom-0 h-0.5 ${
                PROGRESS_COLORS[t.type] || PROGRESS_COLORS.info
              }`}
            />
          </div>
        );
      })}
    </div>
  );
}
