import React from 'react';
import {
  Camera,
  ShieldAlert,
  HardDrive,
  Sparkles,
  BellOff,
  Pentagon,
  Activity,
  Volume2,
  VolumeX,
  Radio,
} from 'lucide-react';
import HouseModeBar from './HouseModeBar';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import EmptyState from './ui/EmptyState';

export default function CommandCenter({
  status,
  cameras,
  recentEvents,
  sseConnected,
  soundEnabled,
  onToggleSound,
  onChangeMode,
  updatingMode,
  isAdmin,
  onSnoozeCamera,
  onOpenRoi,
  onToggleFall,
  onNavigate,
}) {
  const nowMs = Date.now();
  const todayStr = new Date().toLocaleDateString('en-CA');
  const todayEvents = recentEvents.filter(
    (e) => new Date(e.created_at).toLocaleDateString('en-CA') === todayStr
  );
  const redCount = todayEvents.filter((e) => e.alert_level === 'RED').length;
  const yellowCount = todayEvents.filter((e) => e.alert_level === 'YELLOW').length;
  const greenCount = todayEvents.filter((e) => e.alert_level === 'GREEN').length;
  const fallCount = todayEvents.filter((e) => e.fall_detected).length;

  const llmPct =
    status && status.vision_max_daily_calls > 0
      ? Math.min(100, Math.round((status.vision_daily_calls / status.vision_max_daily_calls) * 100))
      : 0;

  return (
    <div className="space-y-6">
      <HouseModeBar
        currentMode={status?.house_mode || 'away'}
        onChangeMode={onChangeMode}
        updating={updatingMode}
      />

      {/* KPI Cards */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Card className="space-y-1">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>Camera Online</span>
            <Camera className="h-4 w-4 text-sky-400" />
          </div>
          <div className="text-2xl font-bold text-ink">
            {status ? status.active_cameras - status.offline_cameras : 0}/{status?.total_cameras || 0}
          </div>
          <div className="text-[11px] text-muted">
            {status?.offline_cameras > 0
              ? `${status.offline_cameras} camera đang mất kết nối`
              : 'Tất cả camera bình thường'}
          </div>
        </Card>

        <Card className="space-y-1">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>Sự kiện hôm nay</span>
            <ShieldAlert className="h-4 w-4 text-rose-400" />
          </div>
          <div className="text-2xl font-bold text-ink">{todayEvents.length}</div>
          <div className="flex gap-2 text-[11px]">
            <span className="text-rose-400">R:{redCount}</span>
            <span className="text-amber-400">Y:{yellowCount}</span>
            <span className="text-emerald-400">G:{greenCount}</span>
          </div>
        </Card>

        <Card className="space-y-1">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>Nghi vấn té ngã</span>
            <Activity className="h-4 w-4 text-purple-400" />
          </div>
          <div className="text-2xl font-bold text-ink">{fallCount}</div>
          <div className="text-[11px] text-muted">F10 Vision LLM</div>
        </Card>

        <Card className="space-y-1">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>Lưu trữ / Đĩa</span>
            <HardDrive className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="text-2xl font-bold text-ink">
            {status?.storage_used_mb ?? 0} MB
          </div>
          <div className="text-[11px] text-muted">
            Trống {status?.disk_free_gb ?? 0} GB
          </div>
        </Card>

        <Card className="col-span-2 lg:col-span-1 space-y-2">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>Quota Vision LLM</span>
            <Sparkles className="h-4 w-4 text-indigo-400" />
          </div>
          <div className="flex items-baseline justify-between">
            <span className="text-lg font-bold text-ink">
              {status?.vision_daily_calls ?? 0}/{status?.vision_max_daily_calls ?? 200}
            </span>
            <span className="text-[11px] text-muted">{status?.vision_provider}</span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              className="h-full rounded-full bg-indigo-500 transition-all"
              style={{ width: `${llmPct}%` }}
            />
          </div>
        </Card>
      </div>

      {/* Camera Grid + Live Feed */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div className="xl:col-span-8 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-muted">
              Lưới Camera trực quan
            </h2>
            <Button variant="ghost" size="xs" onClick={() => onNavigate('cameras')}>
              Quản lý Camera
            </Button>
          </div>

          {cameras.length === 0 ? (
            <EmptyState
              icon={Camera}
              title="Chưa có camera nào"
              description="Thêm camera đầu tiên hoặc dùng Test Simulator với webcam laptop."
              action={
                isAdmin && (
                  <Button onClick={() => onNavigate('cameras')}>Thêm Camera</Button>
                )
              }
            />
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              {cameras.map((cam) => {
                const snapAgeMin = cam.last_snapshot_at
                  ? Math.floor((nowMs - new Date(cam.last_snapshot_at).getTime()) / 60000)
                  : null;
                const isStale = snapAgeMin !== null && snapAgeMin > 10;
                const snoozeRemaining =
                  cam.snoozed_until && new Date(cam.snoozed_until).getTime() > nowMs
                    ? Math.max(
                        1,
                        Math.ceil(
                          (new Date(cam.snoozed_until).getTime() - nowMs) / 60000
                        )
                      )
                    : 0;

                return (
                  <Card key={cam.id} className="overflow-hidden p-0">
                    <div className="relative aspect-video bg-slate-950">
                      {cam.last_snapshot_url ? (
                        <img
                          src={cam.last_snapshot_url}
                          alt={cam.name}
                          className="h-full w-full object-cover"
                        />
                      ) : (
                        <div className="flex h-full items-center justify-center text-xs text-slate-500">
                          Chưa có ảnh chụp
                        </div>
                      )}
                      <div className="absolute left-2.5 top-2.5 flex flex-wrap gap-1.5">
                        <Badge tone={cam.is_offline ? 'red' : cam.is_active ? 'green' : 'neutral'}>
                          {cam.is_offline ? 'Offline' : cam.is_active ? 'Online' : 'Đã tắt'}
                        </Badge>
                        {isStale && <Badge tone="yellow">Ảnh cũ {snapAgeMin}p</Badge>}
                        {snoozeRemaining > 0 && (
                          <Badge tone="yellow">Snooze {snoozeRemaining}p</Badge>
                        )}
                      </div>
                    </div>

                    <div className="p-3.5 space-y-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <div>
                          <div className="text-sm font-semibold text-ink">{cam.name}</div>
                          <div className="text-[11px] text-muted">
                            {cam.last_snapshot_at
                              ? new Date(cam.last_snapshot_at).toLocaleString('vi-VN')
                              : 'Chưa nhận snapshot'}
                          </div>
                        </div>
                        {cam.fall_detection_enabled && <Badge tone="purple">F10</Badge>}
                      </div>

                      <div className="flex flex-wrap gap-1.5">
                        <Button
                          variant="secondary"
                          size="xs"
                          onClick={() => onSnoozeCamera(cam.id, snoozeRemaining > 0 ? 0 : 15)}
                        >
                          <BellOff className="h-3 w-3" />
                          <span>{snoozeRemaining > 0 ? 'Bật lại' : 'Tạm tắt 15p'}</span>
                        </Button>
                        {isAdmin && (
                          <>
                            <Button
                              variant="secondary"
                              size="xs"
                              onClick={() => onOpenRoi(cam)}
                            >
                              <Pentagon className="h-3 w-3" />
                              <span>ROI ({cam.roi_polygons?.length || 0})</span>
                            </Button>
                            <Button
                              variant={cam.fall_detection_enabled ? 'primary' : 'secondary'}
                              size="xs"
                              onClick={() => onToggleFall(cam)}
                            >
                              <span>F10 Té ngã</span>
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

        {/* Live SSE Feed */}
        <div className="xl:col-span-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold uppercase tracking-wider text-muted">
                Luồng sự kiện Real-time
              </h2>
              <Badge tone={sseConnected ? 'green' : 'yellow'}>
                <Radio className="h-3 w-3" />
                <span>{sseConnected ? 'SSE Live' : 'Đang nối lại'}</span>
              </Badge>
            </div>
            <button
              type="button"
              onClick={onToggleSound}
              title={soundEnabled ? 'Tắt chuông cảnh báo' : 'Bật chuông cảnh báo'}
              className="rounded-lg border border-line bg-elevated p-1.5 text-muted hover:text-ink"
            >
              {soundEnabled ? (
                <Volume2 className="h-4 w-4 text-indigo-400" />
              ) : (
                <VolumeX className="h-4 w-4" />
              )}
            </button>
          </div>

          <Card className="space-y-2.5 max-h-[540px] overflow-y-auto">
            {recentEvents.length === 0 ? (
              <div className="py-10 text-center text-xs text-muted">
                Chưa có sự kiện nào gần đây.
              </div>
            ) : (
              recentEvents.slice(0, 12).map((ev) => (
                <div
                  key={ev.id}
                  onClick={() => onNavigate('timeline', { cameraId: ev.camera_id })}
                  className="flex cursor-pointer items-start gap-3 rounded-xl border border-line bg-elevated/60 p-2.5 transition hover:border-indigo-500/40"
                >
                  <img
                    src={ev.annotated_image_url}
                    alt=""
                    className="h-14 w-20 shrink-0 rounded-lg object-cover bg-slate-950"
                  />
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex items-center justify-between gap-1">
                      <span className="truncate text-xs font-semibold text-ink">
                        {ev.camera_name || ev.camera_id}
                      </span>
                      <Badge
                        tone={
                          ev.alert_level === 'RED'
                            ? 'red'
                            : ev.alert_level === 'YELLOW'
                              ? 'yellow'
                              : 'green'
                        }
                      >
                        {ev.fall_detected ? 'TÉ NGÃ' : ev.alert_level}
                      </Badge>
                    </div>
                    <p className="line-clamp-2 text-[11px] text-muted">
                      {ev.ai_description || ev.notes}
                    </p>
                    <div className="text-[10px] text-muted">
                      {new Date(ev.created_at).toLocaleTimeString('vi-VN')}
                      {ev.burst_frames?.length > 1
                        ? ` • Burst ${ev.burst_frames.length} ảnh`
                        : ''}
                    </div>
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
