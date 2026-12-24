import React from 'react';

const TONES = {
  neutral: 'border-line bg-subtle text-secondary',
  green:
    'border-[#34D399]/50 bg-[#ECFDF5] text-[#065F46] dark:border-[#34D399]/35 dark:bg-[#34D399]/15 dark:text-[#6EE7B7]',
  yellow:
    'border-[#FACC15]/60 bg-[#FEFCE8] text-[#854D0E] dark:border-[#FACC15]/35 dark:bg-[#FACC15]/15 dark:text-[#FDE047]',
  peach:
    'border-[#FBB089]/60 bg-[#FFF7ED] text-[#9A3412] dark:border-[#FBB089]/35 dark:bg-[#FBB089]/15 dark:text-[#FDBA74]',
  red:
    'border-[#E95D3A]/45 bg-[#FEF2F2] text-[#991B1B] dark:border-[#E95D3A]/40 dark:bg-[#E95D3A]/18 dark:text-[#FCA5A5]',
  indigo: 'border-strong bg-elevated text-ink',
  purple: 'border-[#FBB089]/60 bg-[#FFF7ED] text-[#9A3412] dark:border-[#FBB089]/35 dark:bg-[#FBB089]/15 dark:text-[#FDBA74]',
};

export default function Badge({ tone = 'neutral', className = '', children }) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold leading-tight tabular-nums ${
        TONES[tone] || TONES.neutral
      } ${className}`}
    >
      {children}
    </span>
  );
}
