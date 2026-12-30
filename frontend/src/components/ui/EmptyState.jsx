import React from 'react';

export default function EmptyState({ icon: Icon, title, description, action }) {
  return (
    <div className="animate-fade-slide-up flex flex-col items-center justify-center rounded-2xl border border-dashed border-strong bg-surface px-6 py-10 text-center">
      {Icon && (
        <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-xl border border-accent-border bg-accent-soft text-accent-text">
          <Icon className="h-5 w-5" />
        </div>
      )}
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      {description && <p className="mt-1 max-w-md text-xs text-muted leading-relaxed">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
