import React, { useState } from 'react';
import logoMark from '../../assets/logo-mark.png';

const SIZE_CLASSES = {
  sm: { box: 'h-7 w-7', title: 'text-[15px]', sub: 'text-[11px]' },
  md: { box: 'h-8 w-8', title: 'text-[15px]', sub: 'text-xs' },
  lg: { box: 'h-12 w-12', title: 'text-lg sm:text-xl', sub: 'text-xs' },
  xl: { box: 'h-14 w-14', title: 'text-xl', sub: 'text-sm' },
};

function FallbackShieldSvg({ className }) {
  return (
    <svg
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="hgShieldGrad" x1="8" y1="8" x2="56" y2="56" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#6366F1" />
          <stop offset="100%" stopColor="#06B6D4" />
        </linearGradient>
      </defs>
      <path
        d="M32 5L11 13.5V30.5C11 44.2 20 55.4 32 59C44 55.4 53 44.2 53 30.5V13.5L32 5Z"
        fill="#10182F"
        stroke="url(#hgShieldGrad)"
        strokeWidth="3.5"
        strokeLinejoin="round"
      />
      <path
        d="M20 30L32 20L44 30V44H36V36H28V44H20V30Z"
        stroke="url(#hgShieldGrad)"
        strokeWidth="2.6"
        strokeLinejoin="round"
      />
      <circle cx="32" cy="30" r="4" fill="#38BDF8" />
    </svg>
  );
}

/**
 * Shared brand logo mark + semantic Be Vietnam Pro wordmark for Light & Dark Mode.
 */
export default function BrandLogo({
  size = 'md',
  showText = true,
  title = 'HomeGuard',
  accentText = '',
  subtitle = '',
  collapsed = false,
  variant = 'auto',
  titleClassName = '',
  className = '',
}) {
  const [imgFailed, setImgFailed] = useState(false);
  const cfg = SIZE_CLASSES[size] || SIZE_CLASSES.md;
  const shouldShowText = Boolean(showText && !collapsed);
  const textTone = variant === 'dark' ? 'text-[#F4F4F6]' : 'text-ink';
  const subTone = variant === 'dark' ? 'text-white/70' : 'text-muted';
  const accentTone = variant === 'dark' ? 'text-[#38BDF8]' : 'text-accent-text';

  return (
    <div className={`inline-flex items-center gap-2.5 min-w-0 ${className}`}>
      <div className={`relative flex shrink-0 items-center justify-center ${cfg.box}`}>
        {!imgFailed ? (
          <img
            src={logoMark}
            alt="HomeGuard AI Logo"
            decoding="async"
            onError={() => setImgFailed(true)}
            className="h-full w-full object-contain drop-shadow-[0_2px_6px_rgba(79,70,229,0.22)] select-none"
          />
        ) : (
          <FallbackShieldSvg className="h-full w-full" />
        )}
      </div>

      {shouldShowText && (
        <div className="min-w-0 leading-tight">
          <div className={`truncate font-bold tracking-tight ${cfg.title} ${textTone} ${titleClassName}`}>
            <span>{title}</span>
            {accentText ? <span className={`ml-1 ${accentTone}`}>{accentText}</span> : null}
          </div>
          {subtitle ? (
            <p className={`mt-0.5 truncate ${cfg.sub} ${subTone}`}>{subtitle}</p>
          ) : null}
        </div>
      )}
    </div>
  );
}
