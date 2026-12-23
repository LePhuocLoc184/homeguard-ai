import React from 'react';

const TONES = {
  neutral: 'border-line bg-elevated text-muted',
  green: 'border-emerald-500/30 bg-emerald-500/15 text-emerald-600 dark:text-emerald-300',
  yellow: 'border-amber-500/30 bg-amber-500/15 text-amber-600 dark:text-amber-300',
  red: 'border-rose-500/30 bg-rose-500/15 text-rose-600 dark:text-rose-300',
  indigo: 'border-indigo-500/30 bg-indigo-500/15 text-indigo-600 dark:text-indigo-300',
  purple: 'border-purple-500/30 bg-purple-500/15 text-purple-600 dark:text-purple-300',
};

export default function Badge({ tone = 'neutral', className = '', children }) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${TONES[tone] || TONES.neutral} ${className}`}
    >
      {children}
    </span>
  );
}
