import React, { useState, useRef, useEffect, useCallback } from 'react';
import { Siren } from 'lucide-react';

const HOLD_MS = 1500;
const RING_R = 9;
const RING_C = 2 * Math.PI * RING_R;

/**
 * Hold-to-trigger SOS button (1.5s continuous press prevents accidental taps).
 * Flat crisp #D94E2D styling matching Wave 1 Minimalist Console without neon glow.
 */
export default function HoldSosButton({
  onTrigger,
  disabled = false,
  compact = false,
  className = '',
}) {
  const [progress, setProgress] = useState(0);
  const [holding, setHolding] = useState(false);
  const rafRef = useRef(null);
  const startRef = useRef(0);
  const firedRef = useRef(false);

  const stopHold = useCallback(() => {
    if (rafRef.current) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    setHolding(false);
    setProgress(0);
  }, []);

  useEffect(() => stopHold, [stopHold]);

  const handlePointerDown = (e) => {
    if (disabled) return;
    if (e.button && e.button !== 0) return;
    firedRef.current = false;
    startRef.current = performance.now();
    setHolding(true);

    const step = (now) => {
      const pct = Math.min(1, (now - startRef.current) / HOLD_MS);
      setProgress(pct);
      if (pct >= 1) {
        firedRef.current = true;
        stopHold();
        if (onTrigger) onTrigger();
        return;
      }
      rafRef.current = requestAnimationFrame(step);
    };
    rafRef.current = requestAnimationFrame(step);
  };

  return (
    <button
      type="button"
      disabled={disabled}
      onPointerDown={handlePointerDown}
      onPointerUp={stopHold}
      onPointerLeave={stopHold}
      onPointerCancel={stopHold}
      onContextMenu={(e) => e.preventDefault()}
      title="Nhấn giữ 1.5 giây để kích hoạt SOS khẩn cấp"
      aria-label="Nhấn giữ 1.5 giây để kích hoạt SOS"
      className={`pressable relative inline-flex select-none touch-none items-center gap-1.5 rounded-[10px] border border-[var(--status-danger)] bg-[#DC2626] px-2.5 text-xs font-semibold text-white shadow-[var(--shadow-sm)] hover:bg-[#B91C1C] disabled:opacity-50 ${
        compact ? 'min-h-[40px] sm:min-h-[34px]' : 'min-h-[44px] sm:min-h-[36px] px-3'
      } ${className}`}
    >
      <span className="relative flex h-5 w-5 items-center justify-center">
        <svg className="absolute inset-0 h-5 w-5 -rotate-90" viewBox="0 0 24 24">
          <circle
            cx="12"
            cy="12"
            r={RING_R}
            fill="none"
            stroke="rgba(255,255,255,0.28)"
            strokeWidth="2"
          />
          {holding && (
            <circle
              cx="12"
              cy="12"
              r={RING_R}
              fill="none"
              stroke="#FFFFFF"
              strokeWidth="2.4"
              strokeLinecap="round"
              strokeDasharray={RING_C}
              strokeDashoffset={RING_C * (1 - progress)}
            />
          )}
        </svg>
        <Siren className="h-3 w-3" strokeWidth={2.2} />
      </span>
      <span>{holding ? 'Giữ...' : 'SOS'}</span>
    </button>
  );
}
