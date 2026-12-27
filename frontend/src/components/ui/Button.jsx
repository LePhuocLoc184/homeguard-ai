import React from 'react';

const VARIANTS = {
  primary:
    'bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)] hover:opacity-90',
  secondary:
    'border border-strong bg-surface text-ink hover:bg-subtle',
  danger:
    'border border-[#E95D3A]/40 bg-[#FEF2F2] text-[#991B1B] hover:bg-[#FEE2E2] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5] dark:hover:bg-[#E95D3A]/25',
  success:
    'border border-[#34D399]/50 bg-[#ECFDF5] text-[#065F46] hover:bg-[#D1FAE5] dark:bg-[#34D399]/15 dark:text-[#6EE7B7] dark:hover:bg-[#34D399]/25',
  ghost:
    'text-muted hover:text-ink hover:bg-subtle',
};

const SIZES = {
  xs: 'min-h-[38px] sm:min-h-[30px] px-2.5 py-1 text-xs rounded-[8px]',
  sm: 'min-h-[44px] sm:min-h-[36px] px-3 py-1.5 text-xs rounded-[10px]',
  md: 'min-h-[44px] sm:min-h-[40px] px-4 py-2 text-sm rounded-[10px]',
};

export default function Button({
  variant = 'primary',
  size = 'md',
  className = '',
  children,
  ...props
}) {
  return (
    <button
      className={`inline-flex select-none items-center justify-center gap-1.5 font-medium touch-manipulation transition-all duration-150 ease-out-expo active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-strong disabled:cursor-not-allowed disabled:opacity-50 disabled:active:scale-100 ${
        VARIANTS[variant] || VARIANTS.primary
      } ${SIZES[size] || SIZES.md} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}
