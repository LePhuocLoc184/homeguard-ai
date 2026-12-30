import React from 'react';

const TONES = {
  neutral: 'border-line bg-subtle text-secondary',
  brand: 'border-accent-border bg-accent-soft text-accent-text',
  indigo: 'border-accent-border bg-accent-soft text-accent-text',
  safe: 'border-[var(--status-safe-border)] bg-[var(--status-safe-soft)] text-[var(--status-safe)]',
  green: 'border-[var(--status-safe-border)] bg-[var(--status-safe-soft)] text-[var(--status-safe)]',
  warn: 'border-[var(--status-warn-border)] bg-[var(--status-warn-soft)] text-[var(--status-warn)]',
  yellow: 'border-[var(--status-warn-border)] bg-[var(--status-warn-soft)] text-[var(--status-warn)]',
  peach: 'border-[var(--status-warn-border)] bg-[var(--status-warn-soft)] text-[var(--status-warn)]',
  danger: 'border-[var(--status-danger-border)] bg-[var(--status-danger-soft)] text-[var(--status-danger)]',
  red: 'border-[var(--status-danger-border)] bg-[var(--status-danger-soft)] text-[var(--status-danger)]',
  info: 'border-[var(--status-info-border)] bg-[var(--status-info-soft)] text-[var(--status-info)]',
  purple: 'border-accent-border bg-accent-soft text-accent-text',
};

const DOT_COLORS = {
  neutral: 'bg-muted',
  brand: 'bg-accent-text',
  indigo: 'bg-accent-text',
  safe: 'bg-[var(--status-safe)]',
  green: 'bg-[var(--status-safe)]',
  warn: 'bg-[var(--status-warn)]',
  yellow: 'bg-[var(--status-warn)]',
  peach: 'bg-[var(--status-warn)]',
  danger: 'bg-[var(--status-danger)]',
  red: 'bg-[var(--status-danger)]',
  info: 'bg-[var(--status-info)]',
  purple: 'bg-accent-text',
};

export default function Badge({
  tone = 'neutral',
  dot = false,
  className = '',
  children,
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold leading-tight tabular-nums ${
        TONES[tone] || TONES.neutral
      } ${className}`}
    >
      {dot && (
        <span
          aria-hidden="true"
          className={`h-1.5 w-1.5 shrink-0 rounded-full ${
            DOT_COLORS[tone] || DOT_COLORS.neutral
          }`}
        />
      )}
      {children}
    </span>
  );
}
