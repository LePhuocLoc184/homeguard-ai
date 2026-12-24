import React, { useState, useEffect, useMemo } from 'react';
import { Search, ArrowRight, Shield, Camera } from 'lucide-react';

export default function CommandPalette({
  open,
  onClose,
  navItems,
  cameras,
  onSelectTab,
  onSetMode,
}) {
  const [query, setQuery] = useState('');

  useEffect(() => {
    if (!open) setQuery('');
  }, [open]);

  const commands = useMemo(() => {
    const items = [];
    navItems.forEach((n) =>
      items.push({
        id: `tab-${n.id}`,
        group: 'Điều hướng',
        label: n.label,
        icon: n.icon,
        run: () => onSelectTab(n.id),
      })
    );
    [
      { id: 'home', label: 'Đổi chế độ: Ở nhà (home)' },
      { id: 'away', label: 'Đổi chế độ: Vắng nhà (away)' },
      { id: 'night', label: 'Đổi chế độ: Ngủ đêm (night)' },
      { id: 'guest', label: 'Đổi chế độ: Có khách (guest)' },
      { id: 'vacation', label: 'Đổi chế độ: Vắng dài ngày (vacation)' },
    ].forEach((m) =>
      items.push({
        id: `mode-${m.id}`,
        group: 'Chế độ nhà',
        label: m.label,
        icon: Shield,
        run: () => onSetMode(m.id),
      })
    );
    cameras.forEach((c) =>
      items.push({
        id: `cam-${c.id}`,
        group: 'Camera',
        label: `${c.name} (${c.id}) — Xem sự kiện`,
        icon: Camera,
        run: () => onSelectTab('timeline', { cameraId: c.id }),
      })
    );

    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (i) => i.label.toLowerCase().includes(q) || i.group.toLowerCase().includes(q)
    );
  }, [query, navItems, cameras, onSelectTab, onSetMode]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/70 px-4 pt-20 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="animate-fade-slide-up w-full max-w-lg overflow-hidden rounded-[20px] border border-line bg-surface shadow-elevated"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 border-b border-line px-4 py-3">
          <Search className="h-4 w-4 text-muted" />
          <input
            type="text"
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Tìm trang, camera hoặc đổi chế độ nhà..."
            className="flex-1 bg-transparent text-sm text-ink placeholder:text-caption focus:outline-none"
          />
          <kbd className="rounded border border-line bg-subtle px-1.5 py-0.5 text-[10px] text-muted">
            ESC
          </kbd>
        </div>

        <div className="max-h-80 overflow-y-auto p-2 space-y-1">
          {commands.length === 0 ? (
            <div className="p-6 text-center text-xs text-muted">
              Không có lệnh phù hợp.
            </div>
          ) : (
            commands.map((cmd) => {
              const Icon = cmd.icon;
              return (
                <button
                  key={cmd.id}
                  type="button"
                  onClick={() => {
                    cmd.run();
                    onClose();
                  }}
                  className="flex w-full items-center justify-between rounded-[10px] px-3 py-2 text-left text-xs text-ink hover:bg-subtle"
                >
                  <div className="flex items-center gap-2.5">
                    <Icon className="h-4 w-4 text-muted" />
                    <span>{cmd.label}</span>
                  </div>
                  <div className="flex items-center gap-1 text-[10px] text-muted">
                    <span>{cmd.group}</span>
                    <ArrowRight className="h-3 w-3" />
                  </div>
                </button>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
