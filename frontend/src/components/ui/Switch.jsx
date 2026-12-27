import React from 'react';

export default function Switch({ checked, onChange, label, disabled = false }) {
  return (
    <label
      className={`inline-flex min-h-[44px] sm:min-h-[36px] items-center gap-2.5 select-none ${
        disabled ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'
      }`}
    >
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`relative inline-flex h-6 w-10 shrink-0 items-center rounded-full transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-strong ${
          checked ? 'bg-[var(--btn-primary-bg)]' : 'bg-strong dark:bg-white/20'
        }`}
      >
        <span
          className={`inline-block h-4 w-4 rounded-full shadow transition-transform duration-200 ease-spring ${
            checked
              ? 'translate-x-5 bg-[var(--btn-primary-fg)]'
              : 'translate-x-1 bg-white dark:bg-[#F4F4F6]'
          }`}
        />
      </button>
      {label && <span className="text-xs font-medium text-ink">{label}</span>}
    </label>
  );
}
