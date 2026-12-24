import React from 'react';

export default function Card({
  elevated = false,
  interactive = false,
  className = '',
  children,
  ...props
}) {
  return (
    <div
      className={`glass-panel rounded-2xl p-4 ${
        elevated ? 'bg-elevated' : ''
      } ${
        interactive
          ? 'transition-transform duration-200 ease-out-expo hover:-translate-y-0.5'
          : ''
      } ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}
