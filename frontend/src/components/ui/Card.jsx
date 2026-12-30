import React from 'react';

export default function Card({
  elevated = false,
  interactive = false,
  padding = 'p-4 md:p-5',
  className = '',
  children,
  ...props
}) {
  return (
    <div
      className={`rounded-2xl border border-line ${padding} transition-all duration-200 ease-out-expo ${
        elevated
          ? 'bg-elevated shadow-[var(--shadow-md),var(--shadow-rim)]'
          : 'bg-surface shadow-[var(--shadow-sm)]'
      } ${
        interactive
          ? 'cursor-pointer hover:-translate-y-0.5 hover:border-strong hover:shadow-[var(--shadow-md)]'
          : ''
      } ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}
