import React, { useState } from 'react';
import {
  Camera,
  ShieldAlert,
  HardDrive,
  Sparkles,
  BellOff,
  Pentagon,
  Activity,
  CheckCircle2,
  AlertOctagon,
  Clock,
  Wrench,
  Cpu,
  Database,
} from 'lucide-react';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import EmptyState from './ui/EmptyState';
import {
  formatTimeVN,
  getVNDateKey,
  parseServerDate,
  remainingMinutesFromUtc,
} from '../utils/datetime';

function formatRelativeAge(isoStr, nowMs) {
  const dt = parseServerDate(isoStr);
  if (!dt) return { label: 'Chưa có ảnh', stale: false };
  const diffMin = Math.max(0, Math.floor((nowMs - dt.getTime()) / 60000));
  if (diffMin < 1) return { label: 'vừa xong', stale: false };
  if (diffMin <= 10) return { label: `${diffMin}p trước`, stale: false };
  if (diffMin < 60) return { label: `cũ ${diffMin}p`, stale: true };
  return { label: `cũ ${Math.floor(diffMin / 60)}h`, stale: true };
}

function remainingMinutes(isoStr, nowMs) {
  return remainingMinutesFromUtc(isoStr, nowMs);
}

export default function CommandCenter({
  status,
  cameras,
  recentEvents,
  todayHourly = [],
  sseConnected = false,
  isAdmin,
  onSnoozeCamera,
  onSystemMaintenance,
  onOpenRoi,
  onToggleFall,
  onNavigate,
  onQuickActionEvent,
}) {
  const [maintNote, setMaintNote] = useState('');
  const nowMs = Date.now();
  const todayStr = getVNDateKey(new Date());
  const todayEvents = recentEvents.filter((e) => getVNDateKey(e.created_at) === todayStr);
  const redToday = todayEvents.filter((e) => e.alert_level === 'RED').length;
  const fallToday = todayEvents.filter((e) => e.fall_detected).length;

  const attentionEvents = recentEvents.filter(
    (e) =>
      !e.acknowledged &&
      !e.is_false_positive &&
      (e.alert_level === 'RED' || e.alert_level === 'YELLOW' || e.fall_detected)
  );

  const llmPct =
    status && status.vision_max_daily_calls > 0
      ? Math.min(100, Math.round((status.vision_daily_calls / status.vision_max_daily_calls) * 100))
      : 0;

  const sysMaintMins = remainingMinutes(status?.maintenance_until, nowMs);
  const maxHourVal = Math.max(1, ...todayHourly.map((h) => h.count || 0));

  return (
    <div className="space-y-5">
      {/* Live System Health Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface px-3.5 py-2 text-xs">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 tabular-nums">
          <span className="inline-flex items-center gap-1.5 font-semibold text-ink">
            <span
              className={`h-2 w-2 rounded-full ${
                sseConnected ? 'bg-emerald-400' : 'bg-slate-500'
              }`}
            />
            {sseConnected ? 'SSE Real-time OK' : 'Đang nối SSE'}
          </span>
          <span className="inline-flex items-center gap-1 text-muted">
            <Database className="h-3.5 w-3.5 text-indigo-400" />
            <span>
              {(status?.db_backend || 'sqlite').toUpperCase()} ({status?.avg_query_ms ?? 0}ms)
            </span>
          </span>
          <span className="inline-flex items-center gap-1 text-muted">
            <Cpu className="h-3.5 w-3.5 text-sky-400" />
            <span>
              AI Queue {status?.ai_queue_active ?? 0}/{status?.ai_queue_max ?? 30}
            </span>
          </span>
          <span className="text-muted">
            RAM {status?.ram_used_mb ?? 0}/{status?.ram_total_mb ?? 0} MB • Đĩa trống{' '}
            {status?.disk_free_percent ?? 100}%
          </span>
        </div>

        {/* Whole-house Maintenance quick selector */}
        <div className="flex flex-wrap items-center gap-1.5">
          {sysMaintMins > 0 ? (
            <Button
              size="xs"
              variant="danger"
              onClick={() => onSystemMaintenance && onSystemMaintenance(0, '')}
            >
              <Wrench className="h-3 w-3" />
              <span>Đang bảo trì toàn nhà ({sysMaintMins}p) — Tắt</span>
            </Button>
          ) : (
            <>
              <input
                type="text"
                placeholder="Ghi chú bảo trì (vd: Thợ điện)"
                value={maintNote}
                onChange={(e) => setMaintNote(e.target.value)}
                className="hidden sm:block w-44 rounded-lg border border-line bg-elevated px-2.5 py-1 text-[11px] text-ink"
              />
              {[30, 60, 120].map((m) => (
                <Button
                  key={m}
                  size="xs"
                  variant="secondary"
                  onClick={() => {
                    onSystemMaintenance && onSystemMaintenance(m, maintNote);
                    setMaintNote('');
                  }}
                >
                  <Wrench className="h-3 w-3 text-amber-400" />
                  <span>{m === 30 ? '30p' : `${m / 60}h`}</span>
                </Button>
              ))}
            </>
          )}
        </div>
      </div>

      {sysMaintMins > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-400">
          <span>
            🔧 <strong>Chế độ Bảo trì toàn nhà đang bật</strong> (còn {sysMaintMins} phút)
            {status?.maintenance_note ? ` — "${status.maintenance_note}"` : ''}. Sự kiện vẫn được ghi log nhưng tạm ngưng gửi Telegram.
          </span>
        </div>
      )}

      {/* Slim 5-KPI Bar */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Card className="p-3.5">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>Cảnh báo đỏ hôm nay</span>
            <ShieldAlert className="h-4 w-4 text-rose-400" />
          </div>
          <div className="mt-1 text-2xl font-bold text-ink tabular-nums">{redToday}</div>
        </Card>

        <Card className="p-3.5">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>Chưa xử lý</span>
            <Clock className="h-4 w-4 text-amber-400" />
          </div>
          <div className="mt-1 text-2xl font-bold text-ink tabular-nums">
            {attentionEvents.length}
          </div>
        </Card>

        <Card className="p-3.5">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>Nghi vấn té ngã</span>
            <Activity className="h-4 w-4 text-purple-400" />
          </div>
          <div className="mt-1 text-2xl font-bold text-ink tabular-nums">{fallToday}</div>
        </Card>

        <Card className="p-3.5">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>Quản gia AI</span>
            <Sparkles className="h-4 w-4 text-sky-400" />
          </div>
          <div className="mt-1 flex items-baseline justify-between tabular-nums">
            <span className="text-xl font-bold text-ink">
              {status?.vision_daily_calls ?? 0}/{status?.vision_max_daily_calls ?? 200}
            </span>
            <span className="text-[11px] text-muted">{status?.vision_provider}</span>
          </div>
          <div className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-elevated">
            <div className="h-full bg-sky-500" style={{ width: `${llmPct}%` }} />
          </div>
        </Card>

        <Card className="col-span-2 lg:col-span-1 p-3.5">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>Ổ cứng trống</span>
            <HardDrive className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-1 flex items-baseline justify-between tabular-nums">
            <span className="text-xl font-bold text-ink">{status?.disk_free_gb ?? 0} GB</span>
            <span className="text-xs text-muted">{status?.disk_free_percent ?? 100}%</span>
          </div>
        </Card>
      </div>

      {/* Activity Mini-Timeline 24h (click any bar to filter Timeline by that hour) */}
      {todayHourly.length > 0 && (
        <Card className="p-3.5 space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-ink">
              Nhịp hoạt động hôm nay (0h–23h)
            </span>
            <span className="text-[11px] text-muted">
              Bấm vào cột giờ để lọc Timeline tương ứng
            </span>
          </div>
          <div className="flex h-12 items-end gap-1 pt-1">
            {todayHourly.map((item) => {
              const pct = Math.round(((item.count || 0) / maxHourVal) * 100);
              const barColor =
                item.red > 0
                  ? 'bg-rose-500 hover:bg-rose-400'
                  : item.count > 0
                    ? 'bg-indigo-500 hover:bg-indigo-400'
                    : 'bg-elevated hover:bg-slate-600/40';
              return (
                <button
                  key={item.hour}
                  type="button"
                  onClick={() => onNavigate('timeline', { hour: item.hour })}
                  title={`${item.hour}:00 — ${item.count} sự kiện${item.red ? ` (${item.red} RED)` : ''}`}
                  className="group flex flex-1 flex-col items-center gap-0.5"
                >
                  <div className="flex h-8 w-full items-end">
                    <div
                      className={`w-full rounded-t transition ${barColor}`}
                      style={{ height: `${item.count > 0 ? Math.max(18, pct) : 10}%` }}
                    />
                  </div>
                  <span className="text-[9px] text-muted tabular-nums">
                    {item.hour % 4 === 0 ? `${item.hour}h` : ''}
                  </span>
                </button>
              );
            })}
          </div>
        </Card>
      )}

      {/* Main Split: 16:9 Camera Grid + Immediate Attention Queue */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div className="xl:col-span-8 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">
              Lưới Camera giám sát (16:9)
            </h2>
            <Button variant="ghost" size="xs" onClick={() => onNavigate('cameras')}>
              Cấu hình Camera
            </Button>
          </div>

          {cameras.length === 0 ? (
            <EmptyState
              icon={Camera}
              title="Chưa có camera nào được kết nối"
              description="Thêm camera FTP/HTTP hoặc mở Simulator để test trực tiếp bằng webcam laptop."
              action={
                <div className="flex gap-2">
                  {isAdmin && (
                    <Button size="sm" onClick={() => onNavigate('cameras')}>
                      Thêm Camera
                    </Button>
                  )}
                  <Button size="sm" variant="secondary" onClick={() => onNavigate('simulator')}>
                    Mở Webcam Simulator
                  </Button>
                </div>
              }
            />
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              {cameras.map((cam) => {
                const age = formatRelativeAge(cam.last_snapshot_at, nowMs);
                const snoozeMins = remainingMinutes(cam.snoozed_until, nowMs);
                const camMaintMins = remainingMinutes(cam.maintenance_until, nowMs);
                const hasActiveRed = attentionEvents.some(
                  (e) => e.camera_id === cam.id && (e.alert_level === 'RED' || e.fall_detected)
                );
                const driftWarn =
                  cam.clock_drift_seconds !== null &&
                  cam.clock_drift_seconds !== undefined &&
                  Math.abs(cam.clock_drift_seconds) > 120;

                return (
                  <Card
                    key={cam.id}
                    className={`overflow-hidden p-0 transition ${
                      hasActiveRed ? 'border-rose-500/70 ring-1 ring-rose-500/30' : ''
                    }`}
                  >
                    <div
                      onClick={() => onNavigate('timeline', { cameraId: cam.id })}
                      className="relative aspect-video cursor-pointer bg-[#070A10]"
                    >
                      {cam.last_snapshot_url ? (
                        <img
                          src={cam.last_snapshot_url}
                          alt={cam.name}
                          loading="lazy"
                          decoding="async"
                          className="h-full w-full object-cover"
                        />
                      ) : (
                        <div className="flex h-full items-center justify-center text-xs text-slate-500">
                          Chưa nhận ảnh chụp
                        </div>
                      )}

                      <div className="absolute left-2.5 top-2.5 flex flex-wrap gap-1.5">
                        <Badge tone={cam.is_offline ? 'red' : cam.is_active ? 'green' : 'neutral'}>
                          {cam.is_offline ? 'Offline' : cam.is_active ? 'Online' : 'Tắt'}
                        </Badge>
                        <Badge tone={age.stale ? 'yellow' : 'neutral'} className="tabular-nums">
                          {age.label}
                        </Badge>
                        {camMaintMins > 0 && (
                          <Badge tone="yellow" className="tabular-nums">
                            Bảo trì {camMaintMins}p
                          </Badge>
                        )}
                        {snoozeMins > 0 && (
                          <Badge tone="yellow" className="tabular-nums">
                            Snooze {snoozeMins}p
                          </Badge>
                        )}
                        {driftWarn && <Badge tone="yellow">Lệch giờ cam</Badge>}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 p-3">
                      <div className="min-w-0">
                        <div className="truncate text-sm font-semibold text-ink">{cam.name}</div>
                        <div className="truncate text-[11px] text-muted">
                          {cam.location || cam.id}
                          {cam.roi_polygons?.length > 0 ? ` • ${cam.roi_polygons.length} vùng` : ''}
                        </div>
                      </div>

                      <div className="flex items-center gap-1.5">
                        <Button
                          variant="secondary"
                          size="xs"
                          onClick={() => onSnoozeCamera(cam.id, snoozeMins > 0 ? 0 : 15)}
                        >
                          <BellOff className="h-3 w-3" />
                          <span>{snoozeMins > 0 ? 'Bật lại' : '15p'}</span>
                        </Button>
                        {isAdmin && (
                          <>
                            <Button variant="secondary" size="xs" onClick={() => onOpenRoi(cam)}>
                              <Pentagon className="h-3 w-3 text-amber-400" />
                              <span>Zone</span>
                            </Button>
                            <Button
                              variant={cam.fall_detection_enabled ? 'primary' : 'secondary'}
                              size="xs"
                              onClick={() => onToggleFall(cam)}
                            >
                              F10
                            </Button>
                          </>
                        )}
                      </div>
                    </div>
                  </Card>
                );
              })}
            </div>
          )}
        </div>

        <div className="xl:col-span-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">
              Sự kiện cần chú ý ngay ({attentionEvents.length})
            </h2>
            <Button variant="ghost" size="xs" onClick={() => onNavigate('timeline')}>
              Xem tất cả
            </Button>
          </div>

          <Card className="space-y-3 max-h-[540px] overflow-y-auto">
            {attentionEvents.length === 0 ? (
              <div className="py-12 text-center space-y-1.5">
                <CheckCircle2 className="mx-auto h-7 w-7 text-emerald-400" />
                <div className="text-xs font-semibold text-ink">Nhà cửa đang yên ổn</div>
                <div className="text-[11px] text-muted">
                  Không có cảnh báo Đỏ / Vàng / Té ngã nào chưa xử lý.
                </div>
              </div>
            ) : (
              attentionEvents.slice(0, 10).map((ev) => (
                <div
                  key={ev.id}
                  className="rounded-xl border border-line bg-elevated p-3 space-y-2.5"
                >
                  <div
                    onClick={() => onNavigate('timeline', { cameraId: ev.camera_id })}
                    className="flex cursor-pointer items-start gap-3"
                  >
                    <img
                      src={ev.thumbnail_url || ev.annotated_image_url}
                      alt=""
                      loading="lazy"
                      decoding="async"
                      className="h-14 w-24 shrink-0 rounded-lg object-cover bg-black"
                    />
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex items-center justify-between gap-1">
                        <span className="truncate text-xs font-semibold text-ink">
                          {ev.camera_name}
                        </span>
                        <Badge tone={ev.alert_level === 'RED' ? 'red' : 'yellow'}>
                          {ev.fall_detected ? 'TÉ NGÃ' : ev.alert_level}
                        </Badge>
                      </div>
                      <p className="line-clamp-2 text-xs font-medium text-ink/90">
                        {ev.ai_description || ev.notes}
                      </p>
                      <div className="text-[11px] text-muted tabular-nums">
                        {formatTimeVN(ev.created_at)}
                      </div>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    <Button
                      size="xs"
                      variant="success"
                      onClick={() => onQuickActionEvent(ev.id, 'ack')}
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      <span>An toàn</span>
                    </Button>
                    <Button
                      size="xs"
                      variant="secondary"
                      onClick={() => onQuickActionEvent(ev.id, 'false_positive')}
                    >
                      <AlertOctagon className="h-3.5 w-3.5" />
                      <span>Báo nhầm</span>
                    </Button>
                  </div>
                </div>
              ))
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
