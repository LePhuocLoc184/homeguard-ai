import React from 'react';

export default function Card({ className = '', children, ...props }) {
  return (
    <div className={`glass-panel rounded-2xl p-4 shadow-sm ${className}`} {...props}>
      {children}
    </div>
  );
}
