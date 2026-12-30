import React, { useEffect, useRef } from 'react';

/**
 * Accessible Popover / DropdownMenu container:
 * - Closes on Esc or outside pointerdown
 * - Supports basic ArrowUp/ArrowDown focus navigation across menu items
 * - Renders high z-index with subtle glass/surface elevation & scale-in motion
 */
export default function DropdownMenu({
  open,
  onClose,
  triggerRef,
  align = 'right',
  widthClass = 'w-64',
  ariaLabel = 'Menu',
  className = '',
  children,
}) {
  const menuRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;

    const onPointerDown = (e) => {
      const target = e.target;
      if (menuRef.current?.contains(target)) return;
      if (triggerRef?.current?.contains(target)) return;
      onClose?.();
    };

    const onKeyDown = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose?.();
        triggerRef?.current?.focus?.();
        return;
      }
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        const focusables = Array.from(
          menuRef.current?.querySelectorAll('button:not(:disabled), [href], [tabindex="0"]') || []
        );
        if (!focusables.length) return;
        e.preventDefault();
        const idx = focusables.indexOf(document.activeElement);
        const nextIdx =
          e.key === 'ArrowDown'
            ? (idx + 1) % focusables.length
            : (idx - 1 + focusables.length) % focusables.length;
        focusables[nextIdx]?.focus?.();
      }
    };

    window.addEventListener('pointerdown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('pointerdown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [open, onClose, triggerRef]);

  if (!open) return null;

  return (
    <div
      ref={menuRef}
      role="menu"
      aria-label={ariaLabel}
      className={`anim-scale-in fixed inset-x-3 top-[calc(env(safe-area-inset-top)+3.85rem)] z-40 rounded-2xl border border-line bg-surface p-2 shadow-elevated sm:absolute sm:inset-x-auto sm:top-full sm:mt-1.5 ${
        align === 'left' ? 'sm:left-0' : 'sm:right-0'
      } ${widthClass} max-w-[calc(100vw-1.5rem)] ${className}`}
    >
      {children}
    </div>
  );
}
