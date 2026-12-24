import React, { useEffect, useRef, useState } from 'react';

/** Smooth GPU-friendly requestAnimationFrame number count-up respecting reduced motion. */
export default function AnimatedNumber({ value = 0, decimals = 0, duration = 420 }) {
  const numericTarget = Number.isFinite(Number(value)) ? Number(value) : 0;
  const [display, setDisplay] = useState(numericTarget);
  const prevRef = useRef(numericTarget);

  useEffect(() => {
    const startVal = prevRef.current;
    if (startVal === numericTarget) {
      setDisplay(numericTarget);
      return undefined;
    }

    const reduceMotion =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    if (reduceMotion || duration <= 0) {
      prevRef.current = numericTarget;
      setDisplay(numericTarget);
      return undefined;
    }

    let rafId = 0;
    const t0 = performance.now();
    const step = (now) => {
      const p = Math.min(1, (now - t0) / duration);
      // ease-out cubic
      const eased = 1 - (1 - p) ** 3;
      const next = startVal + (numericTarget - startVal) * eased;
      setDisplay(next);
      if (p < 1) {
        rafId = requestAnimationFrame(step);
      } else {
        prevRef.current = numericTarget;
      }
    };
    rafId = requestAnimationFrame(step);
    return () => cancelAnimationFrame(rafId);
  }, [numericTarget, duration]);

  const factor = 10 ** decimals;
  const rounded = Math.round(display * factor) / factor;
  return (
    <span className="tabular-nums">
      {decimals > 0 ? rounded.toFixed(decimals) : Math.round(rounded)}
    </span>
  );
}
