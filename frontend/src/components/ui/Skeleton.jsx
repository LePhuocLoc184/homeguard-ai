import React from 'react';

export default function Skeleton({ className = 'h-24 w-full' }) {
  return (
    <div
      className={`animate-pulse rounded-xl bg-slate-800/40 dark:bg-slate-800/70 ${className}`}
    />
  );
}
