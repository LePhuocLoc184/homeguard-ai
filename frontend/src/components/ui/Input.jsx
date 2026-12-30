import React from 'react';

const BASE_FIELD =
  'w-full rounded-[10px] border border-line bg-surface px-3 py-2 text-[16px] md:text-sm text-ink placeholder:text-caption shadow-[var(--shadow-sm)] transition-colors duration-150 focus:border-accent-border focus:outline-none focus:ring-2 focus:ring-[var(--accent-ring)] disabled:cursor-not-allowed disabled:opacity-55';

export function FieldLabel({ htmlFor, children, hint, className = '' }) {
  return (
    <label htmlFor={htmlFor} className={`block space-y-1.5 ${className}`}>
      <span className="flex items-center justify-between gap-2 text-xs font-medium text-secondary">
        <span>{children}</span>
        {hint && <span className="text-[11px] font-normal text-caption">{hint}</span>}
      </span>
    </label>
  );
}

export function Input({ className = '', error = false, ...props }) {
  return (
    <input
      className={`min-h-[44px] sm:min-h-[38px] ${BASE_FIELD} ${
        error ? 'border-[var(--status-danger)] focus:ring-[var(--status-danger-soft)]' : ''
      } ${className}`}
      {...props}
    />
  );
}

export function Select({ className = '', error = false, children, ...props }) {
  return (
    <select
      className={`min-h-[44px] sm:min-h-[38px] ${BASE_FIELD} ${
        error ? 'border-[var(--status-danger)] focus:ring-[var(--status-danger-soft)]' : ''
      } ${className}`}
      {...props}
    >
      {children}
    </select>
  );
}

export function Textarea({ className = '', error = false, rows = 3, ...props }) {
  return (
    <textarea
      rows={rows}
      className={`${BASE_FIELD} leading-relaxed ${
        error ? 'border-[var(--status-danger)] focus:ring-[var(--status-danger-soft)]' : ''
      } ${className}`}
      {...props}
    />
  );
}

export default Input;
