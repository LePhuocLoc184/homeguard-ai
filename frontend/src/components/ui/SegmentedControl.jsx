import React from 'react';

/**
 * Minimalist SegmentedControl with crisp subtle track and GPU-composited sliding pill.
 */
export default function SegmentedControl({
  options,
  value,
  onChange,
  disabled = false,
  compactLabels = false,
  scrollable = false,
  accent = false,
  className = '',
}) {
  if (scrollable) {
    return (
      <div
        role="tablist"
        className={`touch-scroll-x flex items-center gap-1 overflow-x-auto rounded-[10px] border border-line bg-subtle p-1 ${className}`}
      >
        {options.map((opt) => {
          const Icon = opt.icon;
          const active = opt.id === value;
          return (
            <button
              key={opt.id}
              type="button"
              role="tab"
              aria-selected={active}
              disabled={disabled || active}
              onClick={() => onChange(opt.id)}
              title={opt.label}
              className={`pressable flex min-h-[40px] sm:min-h-[30px] shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-[8px] border px-3 sm:px-2.5 py-1 text-xs font-medium transition-colors duration-150 ${
                active
                  ? accent
                    ? 'border-accent-border bg-accent-soft font-semibold text-accent-text shadow-[var(--shadow-sm)]'
                    : 'border-line bg-surface font-semibold text-ink shadow-[var(--shadow-sm)]'
                  : 'border-transparent text-muted hover:text-ink'
              }`}
            >
              {opt.dotColor && (
                <span
                  className="h-1.5 w-1.5 shrink-0 rounded-full"
                  style={{ backgroundColor: opt.dotColor }}
                />
              )}
              {Icon && <Icon className="h-3.5 w-3.5 shrink-0" />}
              <span>{opt.label}</span>
            </button>
          );
        })}
      </div>
    );
  }

  const activeIdx = Math.max(
    0,
    options.findIndex((o) => o.id === value)
  );
  const count = Math.max(1, options.length);

  return (
    <div
      role="tablist"
      className={`relative grid items-center rounded-[10px] border border-line bg-subtle p-0.5 ${className}`}
      style={{ gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))` }}
    >
      {/* Sliding pill indicator (100% GPU transform) */}
      <div
        aria-hidden="true"
        className={`pointer-events-none absolute inset-y-0.5 left-0.5 rounded-[8px] border shadow-[var(--shadow-sm)] transition-transform duration-200 ease-out-expo ${
          accent
            ? 'border-accent-border bg-surface'
            : 'border-line bg-surface'
        }`}
        style={{
          width: `calc((100% - 4px) / ${count})`,
          transform: `translate3d(${activeIdx * 100}%, 0, 0)`,
        }}
      />

      {options.map((opt) => {
        const Icon = opt.icon;
        const active = opt.id === value;
        return (
          <button
            key={opt.id}
            type="button"
            role="tab"
            aria-selected={active}
            disabled={disabled || active}
            onClick={() => onChange(opt.id)}
            title={opt.label}
            className={`relative z-10 flex min-h-[40px] sm:min-h-[30px] items-center justify-center gap-1.5 rounded-[8px] px-2 py-1 text-xs font-medium transition-colors duration-150 ${
              active
                ? accent
                  ? 'font-semibold text-accent-text'
                  : 'font-semibold text-ink'
                : 'text-muted hover:text-ink'
            }`}
          >
            {opt.dotColor && (
              <span
                className="h-1.5 w-1.5 shrink-0 rounded-full"
                style={{ backgroundColor: opt.dotColor }}
              />
            )}
            {Icon && <Icon className="h-3.5 w-3.5 shrink-0" />}
            <span className={compactLabels && !active ? 'hidden lg:inline truncate' : 'truncate'}>
              {opt.label}
            </span>
          </button>
        );
      })}
    </div>
  );
}
