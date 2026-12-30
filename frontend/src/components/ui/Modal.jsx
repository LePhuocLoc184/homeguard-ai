import React, { useEffect } from 'react';
import { X } from 'lucide-react';

export default function Modal({ title, subtitle, onClose, maxWidth = 'max-w-3xl', children }) {
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div
      className="anim-fade-in fixed inset-0 z-50 flex items-end justify-center bg-black/50 p-0 backdrop-blur-sm sm:items-center sm:p-4"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        className={`anim-sheet-up sm:anim-scale-in max-h-[92dvh] w-full ${maxWidth} overflow-y-auto overscroll-contain rounded-t-[22px] border border-line bg-surface p-4 pb-safe shadow-elevated space-y-4 sm:rounded-[20px] sm:p-6`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mx-auto mb-1 h-1 w-10 rounded-full bg-strong sm:hidden" />
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="text-base font-semibold tracking-tight text-ink">{title}</h3>
            {subtitle && <p className="mt-0.5 text-xs text-muted leading-relaxed">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng"
            className="pressable flex h-11 w-11 shrink-0 items-center justify-center rounded-[10px] text-muted hover:bg-subtle hover:text-ink sm:h-9 sm:w-9"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}
