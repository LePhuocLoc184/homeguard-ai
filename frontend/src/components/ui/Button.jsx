import React from 'react';

const VARIANTS = {
  primary: 'bg-indigo-600 text-white hover:bg-indigo-500 shadow-sm shadow-indigo-500/20',
  secondary: 'border border-line bg-elevated text-ink hover:bg-slate-800/10 dark:hover:bg-slate-800',
  danger: 'border border-rose-500/30 bg-rose-500/15 text-rose-500 dark:text-rose-300 hover:bg-rose-500/25',
  success: 'bg-emerald-600 text-white hover:bg-emerald-500',
  ghost: 'text-muted hover:text-ink hover:bg-slate-800/10 dark:hover:bg-slate-800',
};

const SIZES = {
  xs: 'px-2.5 py-1 text-xs rounded-lg',
  sm: 'px-3 py-1.5 text-xs rounded-lg',
  md: 'px-4 py-2 text-sm rounded-xl',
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
      className={`inline-flex items-center justify-center gap-1.5 font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${VARIANTS[variant] || VARIANTS.primary} ${SIZES[size] || SIZES.md} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}
