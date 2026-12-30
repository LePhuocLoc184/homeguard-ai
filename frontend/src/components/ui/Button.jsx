import React from 'react';
import { Loader2 } from 'lucide-react';

const VARIANTS = {
  primary:
    'border border-transparent bg-accent text-accent-fg shadow-[var(--shadow-sm),var(--shadow-rim)] hover:bg-accent-hover',
  secondary:
    'border border-strong bg-surface text-ink shadow-[var(--shadow-sm)] hover:bg-subtle',
  subtle:
    'border border-line bg-subtle text-ink hover:bg-hoverbg',
  danger:
    'border border-[var(--status-danger-border)] bg-[var(--status-danger-soft)] text-[var(--status-danger)] hover:opacity-90',
  success:
    'border border-[var(--status-safe-border)] bg-[var(--status-safe-soft)] text-[var(--status-safe)] hover:opacity-90',
  ghost:
    'border border-transparent text-muted hover:text-ink hover:bg-subtle',
};

const SIZES = {
  xs: 'min-h-[38px] sm:min-h-[30px] px-2.5 py-1 text-xs rounded-[8px]',
  sm: 'min-h-[44px] sm:min-h-[34px] px-3 py-1.5 text-xs rounded-[10px]',
  md: 'min-h-[44px] sm:min-h-[40px] px-4 py-2 text-sm rounded-[10px]',
  lg: 'min-h-[46px] px-5 py-2.5 text-sm rounded-[12px]',
  icon: 'h-11 w-11 sm:h-9 sm:w-9 p-0 rounded-[10px]',
};

export default function Button({
  variant = 'primary',
  size = 'md',
  loading = false,
  disabled = false,
  className = '',
  children,
  ...props
}) {
  return (
    <button
      disabled={disabled || loading}
      className={`pressable inline-flex select-none items-center justify-center gap-1.5 font-medium touch-manipulation focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-ring)] disabled:cursor-not-allowed disabled:opacity-50 disabled:active:scale-100 ${
        VARIANTS[variant] || VARIANTS.primary
      } ${SIZES[size] || SIZES.md} ${className}`}
      {...props}
    >
      {loading && <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden="true" />}
      {children}
    </button>
  );
}
