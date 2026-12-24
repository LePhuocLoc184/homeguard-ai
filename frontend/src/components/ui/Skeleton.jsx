import React from 'react';

export default function Skeleton({ className = 'h-24 w-full' }) {
  return (
    <div className={`hg-shimmer rounded-xl bg-elevated ${className}`} />
  );
}

export function EventCardSkeleton() {
  return (
    <div className="glass-panel flex flex-col gap-4 rounded-2xl p-3.5 sm:flex-row sm:items-start">
      <div className="hg-shimmer aspect-video w-full shrink-0 rounded-xl bg-elevated sm:w-64" />
      <div className="flex-1 space-y-2.5 py-1">
        <div className="flex items-center justify-between gap-2">
          <div className="hg-shimmer h-4 w-40 rounded-lg bg-elevated" />
          <div className="hg-shimmer h-4 w-16 rounded-full bg-elevated" />
        </div>
        <div className="hg-shimmer h-4 w-5/6 rounded-lg bg-elevated" />
        <div className="hg-shimmer h-3 w-2/3 rounded-lg bg-elevated" />
        <div className="flex gap-2 pt-2">
          <div className="hg-shimmer h-7 w-20 rounded-lg bg-elevated" />
          <div className="hg-shimmer h-7 w-20 rounded-lg bg-elevated" />
        </div>
      </div>
    </div>
  );
}
