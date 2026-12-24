import React from 'react';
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
} from 'lucide-react';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import EmptyState from './ui/EmptyState';

function formatRelativeAge(isoStr, nowMs) {
  if (!isoStr) return { label: 'Chưa có ảnh', stale: false };
  const diffMin = Math.max(0, Math.floor((nowMs - new Date(isoStr).getTime()) / 60000));
  if (diffMin < 1) return { label: 'vừa xong', stale: false };
  if (diffMin <= 10) return { label: `${diffMin}p trước`, stale: false };
  if (diffMin < 60) return { label: `cũ ${diffMin}p`, stale: true };
  return { label: `cũ ${Math.floor(diffMin / 60)}h`, stale: true };
}

export default function CommandCenter({
  status,
  cameras,
  recentEvents,
  isAdmin,
  onSnoozeCamera,
  onOpenRoi,
  onToggleFall,
  onNavigate,
  onQuickActionEvent,
}) {
  const nowMs = Date.now();
  const todayStr = new Date().toLocaleDateString('en-CA');
  const todayEvents = recentEvents.filter(
    (e) => new Date(e.created_at).toLocaleDateString('en-CA') === todayStr
  );
  const redToday = todayEvents.filter((e) => e.alert_level === 'RED').length;
  const fallToday = todayEvents.filter((e) => e.fall_detected).length;

  // Action queue: unacknowledged RED / YELLOW / Fall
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

  return (
    <div className="space-y-6">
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
          <div className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-slate-800">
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
                const snoozeMins =
                  cam.snoozed_until && new Date(cam.snoozed_until).getTime() > nowMs
                    ? Math.max(1, Math.ceil((new Date(cam.snoozed_until).getTime() - nowMs) / 60000))
                    : 0;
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
                    {/* Layer 1: Uniform 16:9 Snapshot + Minimal Overlay */}
                    <div
                      onClick={() => onNavigate('timeline', { cameraId: cam.id })}
                      className="relative aspect-video cursor-pointer bg-[#070A10]"
                    >
                      {cam.last_snapshot_url ? (
                        <img
                          src={cam.last_snapshot_url}
                          alt={cam.name}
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
                        {snoozeMins > 0 && (
                          <Badge tone="yellow" className="tabular-nums">
                            Snooze {snoozeMins}p
                          </Badge>
                        )}
                        {driftWarn && <Badge tone="yellow">Lệch giờ cam</Badge>}
                      </div>
                    </div>

                    {/* Layer 2 & 3: Title + Compact Quick Controls */}
                    <div className="flex flex-wrap items-center justify-between gap-2 p-3">
                      <div>
                        <div className="text-sm font-semibold text-ink">{cam.name}</div>
                        <div className="text-[11px] text-muted">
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

        {/* Right: Immediate Attention Queue ("Sự kiện cần chú ý ngay") */}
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
                      src={ev.annotated_image_url}
                      alt=""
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
                        {new Date(ev.created_at).toLocaleTimeString('vi-VN')}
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
