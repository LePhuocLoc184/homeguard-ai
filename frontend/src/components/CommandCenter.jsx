import React, { useMemo, useState } from 'react';
import {
  Camera,
  VideoOff,
  ShieldAlert,
  Sparkles,
  BellOff,
  Pentagon,
  CheckCircle2,
  AlertOctagon,
  Clock,
  Wrench,
  RefreshCw,
  Maximize2,
  ArrowUpRight,
  ArrowRight,
  MoreVertical,
  Crosshair,
  ShieldCheck,
  Home,
  Plane,
  MoonStar,
  ZoomIn,
} from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import Input from './ui/Input';
import EmptyState from './ui/EmptyState';
import AnimatedNumber from './ui/AnimatedNumber';
import SegmentedControl from './ui/SegmentedControl';
import HoldSosButton from './ui/HoldSosButton';
import ImageLightbox from './ui/ImageLightbox';
import FamilyEventCard from './ui/FamilyEventCard';
import {
  formatTimeVN,
  getVNDateKey,
  parseServerDate,
  remainingMinutesFromUtc,
} from '../utils/datetime';
import {
  formatFriendlyEvent,
  formatFriendlyTimestamp,
  getAlertLabel,
  getModeLabel,
} from '../data/uiLabels';

function formatRelativeAge(isoStr, nowMs) {
  const dt = parseServerDate(isoStr);
  if (!dt) return { label: 'Chưa có ảnh', stale: false };
  const diffMin = Math.max(0, Math.floor((nowMs - dt.getTime()) / 60000));
  if (diffMin < 1) return { label: 'vừa xong', stale: false };
  if (diffMin <= 10) return { label: `${diffMin}p trước`, stale: false };
  if (diffMin < 60) return { label: `cũ ${diffMin}p`, stale: true };
  return { label: `cũ ${Math.floor(diffMin / 60)}h`, stale: true };
}

function formatFullDateVN(date) {
  try {
    return new Intl.DateTimeFormat('vi-VN', {
      timeZone: 'Asia/Ho_Chi_Minh',
      weekday: 'long',
      day: 'numeric',
      month: 'long',
      year: 'numeric',
    }).format(date);
  } catch {
    return '';
  }
}

function getHourVN(isoStr) {
  const dt = parseServerDate(isoStr);
  if (!dt) return null;
  try {
    const h = new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Asia/Ho_Chi_Minh',
      hour: '2-digit',
      hour12: false,
    }).format(dt);
    return Number(h) % 24;
  } catch {
    return dt.getHours();
  }
}

function buildSmoothPath(points) {
  if (!points.length) return '';
  if (points.length === 1) return `M ${points[0].x} ${points[0].y}`;
  let d = `M ${points[0].x.toFixed(1)} ${points[0].y.toFixed(1)}`;
  for (let i = 0; i < points.length - 1; i += 1) {
    const p0 = points[i];
    const p1 = points[i + 1];
    const cx = ((p0.x + p1.x) / 2).toFixed(1);
    d += ` C ${cx} ${p0.y.toFixed(1)}, ${cx} ${p1.y.toFixed(1)}, ${p1.x.toFixed(1)} ${p1.y.toFixed(1)}`;
  }
  return d;
}

const CHART_TABS = [
  { id: 'all', label: 'Tất cả sự kiện' },
  { id: 'red', label: 'Cảnh báo Đỏ' },
  { id: 'peaks', label: 'Khung cao điểm' },
];

const BUCKETS = [
  { id: 0, label: '00–05h', start: 0, end: 5 },
  { id: 1, label: '06–11h', start: 6, end: 11 },
  { id: 2, label: '12–17h', start: 12, end: 17 },
  { id: 3, label: '18–23h', start: 18, end: 23 },
];

const MODE_LABELS = {
  home: 'Ở nhà',
  away: 'Vắng nhà',
  night: 'Ngủ đêm',
  guest: 'Có khách',
  vacation: 'Du lịch',
};

export default function CommandCenter({
  user,
  status,
  cameras,
  recentEvents,
  eventSummary = null,
  todayHourly = [],
  sseConnected = false,
  isAdmin,
  uiProfile = 'admin',
  onRefresh,
  onOpenWallboard,
  onSetModeWithOptions,
  onTriggerPanic,
  onSnoozeCamera,
  onSystemMaintenance,
  onOpenRoi,
  onToggleFall,
  onNavigate,
  onQuickActionEvent,
}) {
  const [maintOpen, setMaintOpen] = useState(false);
  const [maintNote, setMaintNote] = useState('');
  const [chartTab, setChartTab] = useState('all');
  const [hoveredIdx, setHoveredIdx] = useState(null);
  const [cameraGroupFilter, setCameraGroupFilter] = useState('ALL');
  const [brokenImgUrls, setBrokenImgUrls] = useState({});
  const [openCamMenuId, setOpenCamMenuId] = useState(null);
  const [camActionBusyId, setCamActionBusyId] = useState(null);
  const [familyLightboxTarget, setFamilyLightboxTarget] = useState(null);

  const nowMs = Date.now();
  const todayStr = eventSummary?.today_date || getVNDateKey(new Date());
  const todayEvents = useMemo(
    () => recentEvents.filter((e) => getVNDateKey(e.created_at) === todayStr),
    [recentEvents, todayStr]
  );

  const todayCount = eventSummary ? eventSummary.today_total : todayEvents.length;
  const redToday = eventSummary
    ? eventSummary.today_red
    : todayEvents.filter((e) => e.alert_level === 'RED').length;
  const redTodayUnhandled = eventSummary
    ? eventSummary.today_red_unhandled
    : todayEvents.filter((e) => e.alert_level === 'RED' && !e.acknowledged).length;
  const fallToday = eventSummary
    ? eventSummary.today_fall
    : todayEvents.filter((e) => e.fall_detected).length;
  const unhandledCount = eventSummary
    ? eventSummary.unhandled_count
    : recentEvents.filter((e) => !e.acknowledged).length;
  const onlineCams = Math.max(
    0,
    (status?.active_cameras || 0) - (status?.offline_cameras || 0)
  );
  const activeCams = status?.active_cameras || 0;

  const attentionEvents = useMemo(
    () =>
      recentEvents.filter(
        (e) =>
          !e.acknowledged &&
          !e.is_false_positive &&
          (e.alert_level === 'RED' || evHasYellowOrFall(e))
      ),
    [recentEvents]
  );
  const attentionCount = eventSummary ? eventSummary.attention_count : attentionEvents.length;

  function evHasYellowOrFall(e) {
    return e.alert_level === 'YELLOW' || Boolean(e.fall_detected);
  }

  const latestEventIso = eventSummary?.latest_event_created_at || recentEvents[0]?.created_at;
  const latestAiTime = latestEventIso
    ? formatRelativeAge(latestEventIso, nowMs).label
    : 'Chưa có';

  const sysMaintMins = remainingMinutesFromUtc(status?.maintenance_until, nowMs);

  const handleQuickRefOrMaint = async (cam, kind) => {
    setOpenCamMenuId(null);
    setCamActionBusyId(cam.id);
    try {
      if (kind === 'reference') {
        await api.setCameraReference(cam.id);
      } else if (kind === 'maint_1h') {
        const curMaint = remainingMinutesFromUtc(cam.maintenance_until, nowMs);
        await api.setCameraMaintenance(cam.id, curMaint > 0 ? 0 : 60, curMaint > 0 ? '' : 'Bảo trì 1h');
      }
      if (onRefresh) await onRefresh();
    } finally {
      setCamActionBusyId(null);
    }
  };

  const effectiveHourly = todayHourly?.length
    ? todayHourly
    : eventSummary?.today_hourly || [];

  // Build 24h normalized series from backend VN (+07:00) hourly data
  const chartSeries = useMemo(() => {
    const map = new Map();
    effectiveHourly.forEach((h) => map.set(h.hour, h));
    const hours = [];
    for (let h = 0; h < 24; h += 1) {
      const row = map.get(h) || { hour: h, count: 0, red: 0 };
      const val =
        chartTab === 'red'
          ? row.red || 0
          : row.count || 0;
      hours.push({
        hour: h,
        count: row.count || 0,
        red: row.red || 0,
        val,
      });
    }
    if (chartTab === 'peaks') {
      const twoHour = [];
      for (let i = 0; i < 24; i += 2) {
        const a = hours[i];
        const b = hours[i + 1];
        twoHour.push({
          hour: i,
          label: `${String(i).padStart(2, '0')}h`,
          count: a.count + b.count,
          red: a.red + b.red,
          val: a.count + b.count,
        });
      }
      return twoHour;
    }
    return hours.map((item) => ({
      ...item,
      label: `${String(item.hour).padStart(2, '0')}h`,
    }));
  }, [effectiveHourly, chartTab]);

  // SVG chart coordinates (viewBox 560 x 190)
  const svgW = 560;
  const svgH = 190;
  const padL = 26;
  const padR = 14;
  const padT = 18;
  const padB = 28;
  const plotW = svgW - padL - padR;
  const plotH = svgH - padT - padB;
  const maxChartVal = Math.max(2, ...chartSeries.map((p) => p.val));

  const svgPoints = chartSeries.map((item, idx) => {
    const x =
      chartSeries.length > 1
        ? padL + (idx / (chartSeries.length - 1)) * plotW
        : padL + plotW / 2;
    const y = padT + plotH - (item.val / maxChartVal) * plotH;
    return { ...item, idx, x, y };
  });

  const linePath = buildSmoothPath(svgPoints);
  const activePoint =
    hoveredIdx !== null && svgPoints[hoveredIdx]
      ? svgPoints[hoveredIdx]
      : null;

  // Build 3x4 Risk Distribution Matrix from backend VN (+07:00) summary (fallback to recentEvents)
  const matrixRows = useMemo(() => {
    if (eventSummary?.risk_matrix?.red) {
      return [
        { key: 'red', label: 'Khẩn cấp', cells: eventSummary.risk_matrix.red },
        { key: 'yellow', label: 'Chú ý', cells: eventSummary.risk_matrix.yellow || [0, 0, 0, 0] },
        { key: 'green', label: 'An toàn', cells: eventSummary.risk_matrix.green || [0, 0, 0, 0] },
      ];
    }
    const counts = {
      red: [0, 0, 0, 0],
      yellow: [0, 0, 0, 0],
      green: [0, 0, 0, 0],
    };
    todayEvents.forEach((ev) => {
      const hr = getHourVN(ev.created_at);
      if (hr === null) return;
      const col = Math.min(3, Math.floor(hr / 6));
      if (ev.alert_level === 'RED' || ev.fall_detected) counts.red[col] += 1;
      else if (ev.alert_level === 'YELLOW') counts.yellow[col] += 1;
      else counts.green[col] += 1;
    });
    return [
      { key: 'red', label: 'Khẩn cấp', cells: counts.red },
      { key: 'yellow', label: 'Chú ý', cells: counts.yellow },
      { key: 'green', label: 'An toàn', cells: counts.green },
    ];
  }, [eventSummary, todayEvents]);

  const getMatrixCellStyle = (rowKey, count) => {
    if (count === 0 || rowKey === 'green') {
      return {
        backgroundColor: 'var(--risk-safe-bg)',
        color: 'var(--risk-safe-fg)',
        borderColor: 'var(--risk-safe-border)',
      };
    }
    if (rowKey === 'yellow') {
      return {
        backgroundColor: 'var(--risk-warn-bg)',
        color: 'var(--risk-warn-fg)',
        borderColor: 'var(--risk-warn-border)',
      };
    }
    return count >= 2
      ? {
          backgroundColor: 'var(--risk-crit-bg)',
          color: 'var(--risk-crit-fg)',
          borderColor: 'var(--risk-crit-border)',
        }
      : {
          backgroundColor: 'var(--risk-high-bg)',
          color: 'var(--risk-high-fg)',
          borderColor: 'var(--risk-high-border)',
        };
  };

  const hasAlerts = attentionCount > 0;

  // ================== FAMILY MODE (Elderly-friendly 3-second clarity) ==================
  if (uiProfile === 'family') {
    const familyLatest = recentEvents.slice(0, 5);
    const familyModes = [
      { id: 'home', label: 'Ở nhà', icon: Home },
      { id: 'away', label: 'Ra ngoài', icon: Plane },
      { id: 'night', label: 'Ngủ đêm', icon: MoonStar },
    ];
    const currentMode = status?.house_mode || 'home';
    const isSingleCam = cameras.length === 1;
    const activeEventLightbox =
      familyLightboxTarget?.kind === 'event'
        ? familyLatest[familyLightboxTarget.idx] || null
        : null;
    const activeCameraLightbox =
      familyLightboxTarget?.kind === 'camera' ? familyLightboxTarget.cam || null : null;

    return (
      <div className="space-y-6">
        {/* 1. Single Clear Hero Status Card */}
        <Card
          elevated
          padding="p-5 sm:p-6"
          className={`border-2 ${
            hasAlerts
              ? 'border-[var(--status-danger-border)] bg-[var(--status-danger-soft)]'
              : 'border-[var(--status-safe-border)] bg-[var(--status-safe-soft)]'
          }`}
        >
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3.5">
              <div
                className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl ${
                  hasAlerts
                    ? 'bg-[#DC2626] text-white'
                    : 'bg-[#15803D] text-white'
                }`}
              >
                {hasAlerts ? (
                  <ShieldAlert className="h-6 w-6" />
                ) : (
                  <ShieldCheck className="h-6 w-6" />
                )}
              </div>
              <div className="min-w-0">
                <h1 className="text-lg sm:text-xl font-bold text-ink leading-snug">
                  {hasAlerts
                    ? `Có ${attentionCount} việc cần xem ngay`
                    : `Nhà đang an toàn · ${onlineCams}/${activeCams} camera đều ổn`}
                </h1>
                <p className="mt-1 text-sm text-secondary capitalize">
                  {formatFullDateVN(new Date())} • Cập nhật lúc {formatTimeVN(new Date().toISOString()).slice(0, 5)}
                </p>
                <p className="mt-1 text-xs font-medium text-secondary">
                  Chế độ hiện tại: <strong className="text-ink">{getModeLabel(currentMode, 'family')}</strong>
                  {!hasAlerts && redToday > 0 ? ` • Hôm nay có ${redToday} việc quan trọng (đã xem)` : ''}
                </p>
              </div>
            </div>

            {hasAlerts && (
              <Button size="lg" variant="primary" className="shrink-0" onClick={() => onNavigate('timeline')}>
                <span>Mở Nhật ký ngay</span>
                <ArrowRight className="h-4 w-4" />
              </Button>
            )}
          </div>
        </Card>

        {/* 2. Three Calm Equal Mode Buttons (>= 56px) */}
        <div className="grid grid-cols-3 gap-2.5 sm:gap-3">
          {familyModes.map((m) => {
            const Icon = m.icon;
            const active = currentMode === m.id;
            return (
              <button
                key={m.id}
                type="button"
                aria-pressed={active}
                onClick={() => onSetModeWithOptions && onSetModeWithOptions(m.id)}
                className={`pressable flex min-h-[56px] flex-col sm:flex-row items-center justify-center gap-1.5 sm:gap-2 rounded-2xl border px-3 py-2.5 text-sm sm:text-base font-semibold transition-colors ${
                  active
                    ? 'border-accent bg-accent-soft text-accent-text ring-2 ring-accent/25 shadow-[var(--shadow-sm)]'
                    : 'border-line bg-surface text-ink shadow-[var(--shadow-sm)] hover:border-accent-border hover:bg-subtle'
                }`}
              >
                <Icon className="h-5 w-5 shrink-0" />
                <span>{m.label}</span>
              </button>
            );
          })}
        </div>

        {/* 3. Balanced Readable Cameras (centered max-w-2xl if 1 cam, 2-col grid if >= 2) */}
        <section className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-base sm:text-lg font-semibold text-ink">Camera nhà mình</h2>
            <span className="text-xs text-muted">Bấm vào ảnh để phóng to</span>
          </div>
          {cameras.length === 0 ? (
            <EmptyState
              icon={Camera}
              title="Chưa có camera nào"
              description="Nhờ quản trị viên kết nối camera để xem hình tại đây."
            />
          ) : (
            <div
              className={
                isSingleCam
                  ? 'max-w-2xl'
                  : 'grid grid-cols-1 gap-4 md:grid-cols-2'
              }
            >
              {cameras.map((cam) => {
                const hasSnap = Boolean(cam.last_snapshot_url && brokenImgUrls[cam.id] !== cam.last_snapshot_url);
                const ageInfo = formatRelativeAge(cam.last_seen_at, nowMs);
                return (
                  <Card
                    key={cam.id}
                    padding="p-0"
                    className="overflow-hidden rounded-2xl"
                  >
                    <button
                      type="button"
                      disabled={!hasSnap}
                      onClick={() => hasSnap && setFamilyLightboxTarget({ kind: 'camera', cam })}
                      aria-label={`Phóng to ảnh camera ${cam.name}`}
                      className={`group relative block w-full overflow-hidden bg-subtle text-left ${
                        isSingleCam ? 'aspect-video max-h-[360px]' : 'aspect-video'
                      } ${hasSnap ? 'cursor-zoom-in' : 'cursor-default'}`}
                    >
                      {hasSnap ? (
                        <>
                          <img
                            src={cam.last_snapshot_url}
                            alt={cam.name}
                            loading="lazy"
                            onError={() =>
                              setBrokenImgUrls((prev) => ({
                                ...prev,
                                [cam.id]: cam.last_snapshot_url,
                              }))
                            }
                            className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.02]"
                          />
                          <span className="pointer-events-none absolute right-2.5 bottom-2.5 inline-flex items-center gap-1 rounded-full bg-black/65 px-2.5 py-1 text-xs font-medium text-white backdrop-blur-sm">
                            <ZoomIn className="h-3.5 w-3.5" />
                            <span>Phóng to</span>
                          </span>
                        </>
                      ) : (
                        <div className="flex h-full flex-col items-center justify-center gap-1.5 text-muted">
                          <VideoOff className="h-6 w-6 opacity-70" />
                          <span className="text-sm">Chưa có ảnh mới</span>
                        </div>
                      )}
                    </button>
                    <div className="flex flex-wrap items-center justify-between gap-2.5 px-4 py-3.5">
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-base font-semibold text-ink">{cam.name}</div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-secondary">
                          <span
                            className={`font-medium ${
                              cam.is_offline ? 'text-[var(--status-danger)]' : 'text-[var(--status-safe)]'
                            }`}
                          >
                            {cam.is_offline ? 'Đang mất kết nối' : 'Đang xem ổn'}
                          </span>
                          <span className="text-muted">• {ageInfo.label}</span>
                        </div>
                      </div>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => onNavigate('timeline', { cameraId: cam.id })}
                      >
                        <span>Xem nhật ký</span>
                        <ArrowRight className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </Card>
                );
              })}
            </div>
          )}
        </section>

        {/* 4. Recent Friendly Events (3-5 latest, unified FamilyEventCard) */}
        <section className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-base sm:text-lg font-semibold text-ink">Việc mới vừa diễn ra</h2>
            <Button size="sm" variant="secondary" onClick={() => onNavigate('timeline')}>
              <span>Xem tất cả</span>
              <ArrowRight className="h-4 w-4" />
            </Button>
          </div>

          {familyLatest.length === 0 ? (
            <EmptyState
              icon={CheckCircle2}
              title="Chưa có sự việc nào mới"
              description="Nhà cửa đang yên ổn."
            />
          ) : (
            <div className="space-y-3">
              {familyLatest.map((ev, idx) => {
                const imgSrc = ev.annotated_image_url || ev.thumbnail_url || ev.raw_image_url;
                return (
                  <FamilyEventCard
                    key={ev.id}
                    event={ev}
                    broken={Boolean(imgSrc && brokenImgUrls[`ev-${ev.id}`] === imgSrc)}
                    onImageError={() =>
                      imgSrc && setBrokenImgUrls((prev) => ({ ...prev, [`ev-${ev.id}`]: imgSrc }))
                    }
                    onAck={(item) => onQuickActionEvent && onQuickActionEvent(item.id, 'ack')}
                    onZoom={() => setFamilyLightboxTarget({ kind: 'event', idx })}
                    showStarAction
                    onToggleStar={(item) =>
                      onQuickActionEvent &&
                      onQuickActionEvent(item.id, item.is_starred ? 'unstar' : 'star')
                    }
                  />
                );
              })}
            </div>
          )}
        </section>

        {/* 5. Isolated Bottom SOS Card (Hold 1.5s prevents accidental scroll taps) */}
        {onTriggerPanic && (
          <Card className="border-[var(--status-danger-border)] bg-[var(--status-danger-soft)] flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <div>
              <div className="text-sm font-bold text-[var(--status-danger)]">
                Cần trợ giúp khẩn cấp?
              </div>
              <p className="text-xs text-secondary">
                Nhấn và giữ nút đỏ 1,5 giây để báo động tới người thân.
              </p>
            </div>
            <HoldSosButton onTrigger={() => onTriggerPanic('Gia đình SOS')} />
          </Card>
        )}

        <ImageLightbox
          uiProfile="family"
          event={activeEventLightbox}
          pair={
            activeEventLightbox
              ? {
                  raw: activeEventLightbox.raw_image_url,
                  ann: activeEventLightbox.annotated_image_url,
                }
              : undefined
          }
          hasPrev={
            familyLightboxTarget?.kind === 'event' && familyLightboxTarget.idx > 0
          }
          hasNext={
            familyLightboxTarget?.kind === 'event' &&
            familyLightboxTarget.idx < familyLatest.length - 1
          }
          onPrev={() =>
            setFamilyLightboxTarget((prev) =>
              prev?.kind === 'event' && prev.idx > 0
                ? { kind: 'event', idx: prev.idx - 1 }
                : prev
            )
          }
          onNext={() =>
            setFamilyLightboxTarget((prev) =>
              prev?.kind === 'event' && prev.idx < familyLatest.length - 1
                ? { kind: 'event', idx: prev.idx + 1 }
                : prev
            )
          }
          onAck={
            activeEventLightbox
              ? () => onQuickActionEvent && onQuickActionEvent(activeEventLightbox.id, 'ack')
              : undefined
          }
          onToggleStar={
            activeEventLightbox
              ? () =>
                  onQuickActionEvent &&
                  onQuickActionEvent(
                    activeEventLightbox.id,
                    activeEventLightbox.is_starred ? 'unstar' : 'star'
                  )
              : undefined
          }
          open={Boolean(activeCameraLightbox?.last_snapshot_url)}
          slides={
            activeCameraLightbox
              ? [
                  {
                    src: activeCameraLightbox.last_snapshot_url,
                    title: activeCameraLightbox.name || 'Camera',
                    subtitle: `${
                      activeCameraLightbox.is_offline ? 'Đang mất kết nối' : 'Đang xem ổn'
                    } • ${formatFriendlyTimestamp(activeCameraLightbox.last_seen_at)}`,
                  },
                ]
              : []
          }
          index={0}
          onClose={() => setFamilyLightboxTarget(null)}
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* 1. Welcome & Hero Status Strip (scannable in 2 seconds) */}
      <div className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3 sm:gap-4">
          <div className="min-w-0">
            <h1 className="text-[22px] sm:text-[26px] font-semibold tracking-[-0.02em] text-ink leading-tight">
              Chào mừng trở lại, {user?.username || 'Admin'}
            </h1>
            <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-muted">
              <span className="capitalize">{formatFullDateVN(new Date())}</span>
              <span className="text-caption hidden sm:inline">•</span>
              <span className="tabular-nums text-[11px] sm:text-xs">
                {(status?.db_backend || 'sqlite').toUpperCase()} ({status?.avg_query_ms ?? 0}ms) • Queue{' '}
                {status?.ai_queue_active ?? 0}/{status?.ai_queue_max ?? 30} • RAM{' '}
                {status?.ram_used_mb ?? 0}/{status?.ram_total_mb ?? 0} MB • Đĩa trống{' '}
                {status?.disk_free_percent ?? 100}% ({status?.disk_free_gb ?? 0} GB)
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Button
              size="icon"
              variant="secondary"
              onClick={() => onRefresh && onRefresh()}
              title="Làm mới dữ liệu"
              aria-label="Làm mới dữ liệu"
            >
              <RefreshCw className="h-4 w-4" strokeWidth={1.75} />
            </Button>

            <Button
              size="icon"
              variant="secondary"
              onClick={() => onOpenWallboard && onOpenWallboard()}
              title="Mở Wallboard TV"
              aria-label="Mở Wallboard TV"
            >
              <Maximize2 className="h-4 w-4" strokeWidth={1.75} />
            </Button>

            {sysMaintMins > 0 ? (
              <Button
                size="sm"
                variant="danger"
                onClick={() => onSystemMaintenance && onSystemMaintenance(0, '')}
              >
                <Wrench className="h-3.5 w-3.5" />
                <span>Tắt bảo trì ({sysMaintMins}p)</span>
              </Button>
            ) : (
              <Button
                size="sm"
                variant={maintOpen ? 'subtle' : 'secondary'}
                onClick={() => setMaintOpen((o) => !o)}
                title="Bảo trì toàn nhà"
              >
                <Wrench className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span className="hidden sm:inline">Bảo trì</span>
              </Button>
            )}
          </div>
        </div>

        {/* Hero Status Strip */}
        <Card elevated className="flex flex-col gap-3.5 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start sm:items-center gap-3 min-w-0">
            <div
              className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border ${
                hasAlerts
                  ? 'border-[var(--status-danger-border)] bg-[var(--status-danger-soft)] text-[var(--status-danger)]'
                  : 'border-[var(--status-safe-border)] bg-[var(--status-safe-soft)] text-[var(--status-safe)]'
              }`}
            >
              {hasAlerts ? (
                <ShieldAlert className="h-5 w-5" />
              ) : (
                <ShieldCheck className="h-5 w-5" />
              )}
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm sm:text-base font-semibold text-ink">
                  {hasAlerts
                    ? `Có ${attentionCount} cảnh báo cần xem`
                    : 'Hệ thống bình thường'}
                </span>
                <Badge tone="brand" dot>
                  {getModeLabel(status?.house_mode || 'home', uiProfile)}
                </Badge>
                {!hasAlerts && redToday > 0 && (
                  <span className="text-xs font-medium text-secondary">
                    ({redToday} cảnh báo đỏ hôm nay đã xử lý)
                  </span>
                )}
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-xs text-muted tabular-nums">
                <span>
                  {onlineCams}/{activeCams} camera live
                </span>
                <span>•</span>
                <span>Phân tích AI gần nhất: {latestAiTime}</span>
                <span>•</span>
                <span>{sseConnected ? 'SSE Real-time' : 'Đang đồng bộ SSE'}</span>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {onSetModeWithOptions && (
              <>
                <Button
                  size="xs"
                  variant="subtle"
                  onClick={() => onSetModeWithOptions('away', { delaySeconds: 30 })}
                >
                  Rời nhà 30s
                </Button>
                <Button
                  size="xs"
                  variant="subtle"
                  onClick={() =>
                    onSetModeWithOptions('guest', {
                      revertAfterMinutes: 180,
                      revertToMode: 'home',
                    })
                  }
                >
                  Có khách 3h
                </Button>
              </>
            )}
            <Button size="sm" variant="primary" onClick={() => onNavigate('timeline', { resetFilters: true, quickFilter: hasAlerts ? 'unack' : '' })}>
              <span>{hasAlerts ? 'Xem cảnh báo' : 'Xem sự kiện'}</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </Card>
      </div>

      {/* Inline Maintenance Quick Bar */}
      {(maintOpen || sysMaintMins > 0) && (
        <div className="anim-slide-up flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-subtle px-4 py-3 text-xs">
          {sysMaintMins > 0 ? (
            <span className="text-ink">
              <strong>Đang bật Bảo trì toàn nhà</strong> (còn {sysMaintMins} phút)
              {status?.maintenance_note ? ` — "${status.maintenance_note}"` : ''}. Hệ thống vẫn ghi log nhưng tạm ngưng gửi{' '}
              {(status?.telegram_ui_hidden ?? true) ? 'thông báo đẩy.' : 'Telegram.'}
            </span>
          ) : (
            <>
              <span className="font-medium text-secondary">
                Tạm ngưng cảnh báo {(status?.telegram_ui_hidden ?? true) ? 'thông báo' : 'Telegram'} toàn nhà trong lúc dọn dẹp / có thợ:
              </span>
              <div className="flex w-full sm:w-auto flex-wrap items-center gap-2">
                <Input
                  type="text"
                  placeholder="Ghi chú (vd: Thợ điện)"
                  value={maintNote}
                  onChange={(e) => setMaintNote(e.target.value)}
                  className="w-full sm:w-48"
                />
                {[30, 60, 120].map((m) => (
                  <Button
                    key={m}
                    size="xs"
                    variant="secondary"
                    onClick={() => {
                      onSystemMaintenance && onSystemMaintenance(m, maintNote);
                      setMaintNote('');
                      setMaintOpen(false);
                    }}
                  >
                    {m === 30 ? '30 phút' : `${m / 60} giờ`}
                  </Button>
                ))}
              </div>
            </>
          )}
        </div>
      )}

      {/* 2. KPI Bento Grid (grid-cols-2 lg:grid-cols-4, 40ms stagger) */}
      <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        <Card
          interactive
          style={{ '--stagger-delay': '0ms' }}
          onClick={() => onNavigate('cameras')}
          className="animate-stagger-item flex flex-col justify-between"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="text-[26px] sm:text-[34px] font-semibold leading-none tracking-[-0.02em] text-ink tabular-nums">
              <AnimatedNumber value={onlineCams} />/{activeCams}
            </div>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[var(--status-safe-soft)] text-[var(--status-safe)]">
              <Camera className="h-4 w-4" strokeWidth={1.75} />
            </span>
          </div>
          <div className="mt-4 sm:mt-6">
            <div className="text-xs font-medium text-secondary">Camera hoạt động</div>
            <div className="mt-0.5 truncate text-[11px] text-caption tabular-nums">
              {cameras.length} thiết bị • Trống {status?.disk_free_gb ?? 0}
              {status?.disk_total_gb ? `/${status.disk_total_gb}` : ''} GB
            </div>
          </div>
        </Card>

        <Card
          interactive
          style={{ '--stagger-delay': '40ms' }}
          onClick={() => onNavigate('timeline', { resetFilters: true, alertLevel: 'RED', date: todayStr })}
          className="animate-stagger-item flex flex-col justify-between"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="text-[26px] sm:text-[34px] font-semibold leading-none tracking-[-0.02em] text-ink tabular-nums">
              <AnimatedNumber value={redToday} />
            </div>
            <span
              className={`flex h-8 w-8 items-center justify-center rounded-lg ${
                redToday > 0
                  ? 'bg-[var(--status-danger-soft)] text-[var(--status-danger)]'
                  : 'bg-subtle text-muted'
              }`}
            >
              <ShieldAlert className="h-4 w-4" strokeWidth={1.75} />
            </span>
          </div>
          <div className="mt-4 sm:mt-6">
            <div className="text-xs font-medium text-secondary">Cảnh báo đỏ hôm nay</div>
            <div className="mt-0.5 truncate text-[11px] text-caption tabular-nums">
              {redToday > 0
                ? `${Math.max(0, redToday - redTodayUnhandled)} đã xử lý • ${redTodayUnhandled} chưa xử lý${fallToday > 0 ? ` • ${fallToday} té ngã` : ''}`
                : `${fallToday} nghi vấn té ngã (F10)`}
            </div>
          </div>
        </Card>

        <Card
          interactive
          style={{ '--stagger-delay': '80ms' }}
          onClick={() =>
            onNavigate(
              'timeline',
              unhandledCount > 0
                ? { resetFilters: true, quickFilter: 'unack' }
                : { resetFilters: true, date: todayStr }
            )
          }
          className="animate-stagger-item flex flex-col justify-between"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="text-[26px] sm:text-[34px] font-semibold leading-none tracking-[-0.02em] text-ink tabular-nums">
              <AnimatedNumber value={unhandledCount} />
            </div>
            <span
              className={`flex h-8 w-8 items-center justify-center rounded-lg ${
                unhandledCount > 0
                  ? 'bg-[var(--status-warn-soft)] text-[var(--status-warn)]'
                  : 'bg-subtle text-muted'
              }`}
            >
              <Clock className="h-4 w-4" strokeWidth={1.75} />
            </span>
          </div>
          <div className="mt-4 sm:mt-6">
            <div className="text-xs font-medium text-secondary">Cần xử lý ngay</div>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onNavigate('timeline', { resetFilters: true, date: todayStr });
              }}
              className="mt-0.5 inline-flex items-center gap-1 truncate text-[11px] font-medium text-accent-text hover:underline tabular-nums"
            >
              <span>{todayCount} sự kiện hôm nay →</span>
            </button>
          </div>
        </Card>

        <Card
          interactive
          style={{ '--stagger-delay': '120ms' }}
          onClick={() => onNavigate('assistant')}
          className="animate-stagger-item flex flex-col justify-between"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="text-[26px] sm:text-[34px] font-semibold leading-none tracking-[-0.02em] text-ink tabular-nums">
              <AnimatedNumber value={status?.vision_daily_calls ?? 0} />
            </div>
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent-soft text-accent-text">
              <Sparkles className="h-4 w-4" strokeWidth={1.75} />
            </span>
          </div>
          <div className="mt-4 sm:mt-6">
            <div className="text-xs font-medium text-secondary">Lượt Quản gia AI</div>
            <div className="mt-0.5 truncate text-[11px] text-caption tabular-nums">
              Hạn mức {status?.vision_daily_calls ?? 0}/{status?.vision_max_daily_calls ?? 200} • {status?.vision_provider || 'mock'}
            </div>
          </div>
        </Card>
      </div>

      {/* 3. Middle Analytics Row (~55% Left Hatched Line Chart / ~45% Right Risk Matrix) */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Card className="lg:col-span-7 flex flex-col justify-between space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-ink">
                Nhịp hoạt động hôm nay (0h–23h)
              </h2>
              <p className="text-[11px] text-muted">
                Bấm vào điểm giờ trên biểu đồ để lọc nhanh Timeline tương ứng
              </p>
            </div>
            <Button
              size="icon"
              variant="secondary"
              onClick={() => onNavigate('analytics')}
              title="Mở Phân tích chi tiết"
              aria-label="Mở Phân tích chi tiết"
              className="!h-8 !w-8"
            >
              <ArrowUpRight className="h-4 w-4" />
            </Button>
          </div>

          <div className="sm:hidden">
            <SegmentedControl
              options={CHART_TABS}
              value={chartTab}
              onChange={setChartTab}
              scrollable
              accent
              className="w-full"
            />
          </div>
          <div className="hidden sm:block">
            <SegmentedControl
              options={CHART_TABS}
              value={chartTab}
              onChange={setChartTab}
              accent
              className="w-full"
            />
          </div>

          <div className="relative">
            <svg
              viewBox={`0 0 ${svgW} ${svgH}`}
              className="h-48 w-full overflow-visible select-none"
              role="img"
              aria-label="Biểu đồ nhịp hoạt động theo giờ"
            >
              <defs>
                <pattern
                  id="hg-hatch-yellow"
                  width="8"
                  height="8"
                  patternTransform="rotate(45 0 0)"
                  patternUnits="userSpaceOnUse"
                >
                  <rect width="8" height="8" style={{ fill: 'var(--chart-yellow-bg)' }} />
                  <line
                    x1="0"
                    y1="0"
                    x2="0"
                    y2="8"
                    strokeWidth="1.6"
                    style={{ stroke: 'var(--chart-yellow-stripe)' }}
                  />
                </pattern>
                <pattern
                  id="hg-hatch-mint"
                  width="8"
                  height="8"
                  patternTransform="rotate(45 0 0)"
                  patternUnits="userSpaceOnUse"
                >
                  <rect width="8" height="8" style={{ fill: 'var(--chart-mint-bg)' }} />
                  <line
                    x1="0"
                    y1="0"
                    x2="0"
                    y2="8"
                    strokeWidth="1.6"
                    style={{ stroke: 'var(--chart-mint-stripe)' }}
                  />
                </pattern>
              </defs>

              <rect
                x={padL}
                y={padT}
                width={plotW * 0.5}
                height={plotH}
                rx="6"
                fill="url(#hg-hatch-yellow)"
              />
              <rect
                x={padL + plotW * 0.5}
                y={padT}
                width={plotW * 0.5}
                height={plotH}
                rx="6"
                fill="url(#hg-hatch-mint)"
              />

              {[0, 0.5, 1].map((frac) => {
                const y = padT + plotH * (1 - frac);
                const val = Math.round(maxChartVal * frac);
                return (
                  <g key={frac}>
                    <line
                      x1={padL}
                      y1={y}
                      x2={padL + plotW}
                      y2={y}
                      style={{ stroke: 'var(--border-subtle)' }}
                      strokeDasharray={frac > 0 ? '3 3' : undefined}
                    />
                    <text
                      x={padL - 6}
                      y={y + 3}
                      textAnchor="end"
                      className="fill-caption text-[10px] tabular-nums"
                    >
                      {val}
                    </text>
                  </g>
                );
              })}

              {linePath && (
                <path
                  d={linePath}
                  fill="none"
                  style={{ stroke: 'var(--chart-line)' }}
                  strokeWidth="2.1"
                  strokeLinecap="round"
                />
              )}

              {activePoint && (
                <>
                  <line
                    x1={activePoint.x}
                    y1={padT}
                    x2={activePoint.x}
                    y2={padT + plotH}
                    style={{ stroke: 'var(--accent)' }}
                    strokeOpacity="0.45"
                    strokeDasharray="3 3"
                  />
                  <circle
                    cx={activePoint.x}
                    cy={activePoint.y}
                    r="4.5"
                    style={{ fill: 'var(--chart-dot-fill)', stroke: 'var(--accent)' }}
                    strokeWidth="2.2"
                  />
                </>
              )}

              {svgPoints.map((pt, i) =>
                chartTab === 'peaks' || i % 4 === 0 || i === svgPoints.length - 1 ? (
                  <text
                    key={pt.hour}
                    x={pt.x}
                    y={svgH - 6}
                    textAnchor="middle"
                    className="fill-caption text-[10px] tabular-nums"
                  >
                    {pt.label}
                  </text>
                ) : null
              )}

              {svgPoints.map((pt) => {
                const sliceW = plotW / Math.max(1, svgPoints.length);
                return (
                  <rect
                    key={pt.hour}
                    x={pt.x - sliceW / 2}
                    y={padT}
                    width={sliceW}
                    height={plotH}
                    fill="transparent"
                    className="cursor-pointer"
                    onMouseEnter={() => setHoveredIdx(pt.idx)}
                    onMouseLeave={() => setHoveredIdx(null)}
                    onClick={() =>
                      onNavigate(
                        'timeline',
                        chartTab === 'peaks'
                          ? {
                              resetFilters: true,
                              date: todayStr,
                              hourStart: pt.hour,
                              hourEnd: pt.hour + 1,
                            }
                          : {
                              resetFilters: true,
                              date: todayStr,
                              hour: pt.hour,
                              alertLevel: chartTab === 'red' ? 'RED' : '',
                            }
                      )
                    }
                  />
                );
              })}
            </svg>

            {activePoint && (
              <div
                className="pointer-events-none absolute top-1 z-10 -translate-x-1/2 rounded-lg border px-2.5 py-1 text-[11px] shadow-elevated tabular-nums whitespace-nowrap"
                style={{
                  left: `${Math.min(82, Math.max(18, (activePoint.x / svgW) * 100))}%`,
                  backgroundColor: 'var(--chart-tooltip-bg)',
                  borderColor: 'var(--chart-tooltip-border)',
                }}
              >
                <span className="font-semibold text-ink">{activePoint.hour}:00</span>{' '}
                <span className="text-muted">• {activePoint.count} sự kiện</span>
                {activePoint.red > 0 && (
                  <span className="ml-1 font-semibold text-[var(--status-danger)]">
                    ({activePoint.red} RED)
                  </span>
                )}
              </div>
            )}
          </div>
        </Card>

        <Card className="lg:col-span-5 flex flex-col justify-between space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-ink">
                Phân bố mức cảnh báo hôm nay
              </h2>
              <p className="text-[11px] text-muted">
                Tổng hợp theo giờ Asia/Ho_Chi_Minh từ sự kiện thực tế
              </p>
            </div>
            <Button
              size="icon"
              variant="secondary"
              onClick={() => onNavigate('timeline', { resetFilters: true })}
              title="Mở Nhật ký sự kiện"
              aria-label="Mở Nhật ký sự kiện"
              className="!h-8 !w-8"
            >
              <ArrowUpRight className="h-4 w-4" />
            </Button>
          </div>

          <div className="space-y-2.5">
            {matrixRows.map((row) => (
              <div key={row.key} className="grid grid-cols-12 items-center gap-1.5 sm:gap-2">
                <div className="col-span-4 sm:col-span-3 truncate text-xs font-medium text-muted">
                  {row.label}
                </div>
                <div className="col-span-8 sm:col-span-9 grid grid-cols-4 gap-1.5 sm:gap-2">
                  {row.cells.map((count, colIdx) => (
                    <button
                      key={colIdx}
                      type="button"
                      disabled={count === 0}
                      onClick={() =>
                        count > 0 &&
                        onNavigate('timeline', {
                          resetFilters: true,
                          alertLevel: row.key === 'red' ? 'RED' : row.key === 'yellow' ? 'YELLOW' : 'GREEN',
                          date: todayStr,
                          hourStart: BUCKETS[colIdx].start,
                          hourEnd: BUCKETS[colIdx].end,
                        })
                      }
                      style={getMatrixCellStyle(row.key, count)}
                      title={`${row.label} (${BUCKETS[colIdx].label}): ${count} sự kiện`}
                      className={`pressable flex h-11 sm:h-12 items-center justify-center rounded-xl border text-sm font-semibold tabular-nums transition-transform duration-150 ${
                        count > 0 ? 'cursor-pointer hover:scale-[1.03]' : 'cursor-default'
                      }`}
                    >
                      {count}
                    </button>
                  ))}
                </div>
              </div>
            ))}

            <div className="grid grid-cols-12 items-center gap-1.5 sm:gap-2 pt-1">
              <div className="col-span-4 sm:col-span-3" />
              <div className="col-span-8 sm:col-span-9 grid grid-cols-4 gap-1.5 sm:gap-2 text-center text-[10px] sm:text-[11px] text-caption tabular-nums">
                {BUCKETS.map((b) => (
                  <span key={b.id}>{b.label}</span>
                ))}
              </div>
            </div>
          </div>
        </Card>
      </div>

      {/* 4. Camera 16:9 Grid (scrim overlay + subtle hover zoom + compact actions) */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-ink">Camera giám sát (16:9)</h2>
            <p className="text-xs text-muted">
              Ảnh mới nhất từ FTP/HTTP • Bật nhanh F10, Snooze 15p hoặc chỉnh vùng ROI
            </p>
          </div>
          <Button variant="secondary" size="sm" onClick={() => onNavigate('cameras')}>
            <span>Quản lý camera</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        </div>

        {(() => {
          const groupNames = Array.from(
            new Set(cameras.map((c) => (c.group_name || '').trim()).filter(Boolean))
          );
          if (!groupNames.length) return null;
          return (
            <div className="flex flex-wrap items-center gap-1.5">
              {['ALL', ...groupNames].map((grp) => {
                const active = cameraGroupFilter === grp;
                return (
                  <button
                    key={grp}
                    type="button"
                    onClick={() => setCameraGroupFilter(grp)}
                    className={`pressable min-h-[36px] sm:min-h-[30px] rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                      active
                        ? 'border-accent-border bg-accent-soft font-semibold text-accent-text'
                        : 'border-line bg-surface text-muted hover:text-ink'
                    }`}
                  >
                    {grp === 'ALL' ? `Tất cả (${cameras.length})` : grp}
                  </button>
                );
              })}
            </div>
          );
        })()}

        {cameras.length === 0 ? (
          <EmptyState
            icon={Camera}
            title="Chưa có camera nào được kết nối"
            description="Thêm camera FTP/HTTP hoặc mở Simulator để test trực tiếp bằng webcam laptop."
            action={
              <div className="flex flex-wrap justify-center gap-2">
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
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {(cameraGroupFilter === 'ALL'
              ? cameras
              : cameras.filter((c) => (c.group_name || '').trim() === cameraGroupFilter)
            ).map((cam) => {
              const age = formatRelativeAge(cam.last_snapshot_at, nowMs);
              const snoozeMins = remainingMinutesFromUtc(cam.snoozed_until, nowMs);
              const camMaintMins = remainingMinutesFromUtc(cam.maintenance_until, nowMs);
              const hasActiveRed = attentionEvents.some(
                (e) => e.camera_id === cam.id && (e.alert_level === 'RED' || e.fall_detected)
              );
              const driftWarn =
                cam.clock_drift_seconds !== null &&
                cam.clock_drift_seconds !== undefined &&
                Math.abs(cam.clock_drift_seconds) > 120;
              const menuOpen = openCamMenuId === cam.id;

              return (
                <Card
                  key={cam.id}
                  padding="p-0"
                  className={`group overflow-visible rounded-xl ${
                    hasActiveRed ? 'border-[var(--status-danger-border)]' : ''
                  }`}
                >
                  <div
                    onClick={() => onNavigate('timeline', { resetFilters: true, cameraId: cam.id })}
                    className="relative aspect-video cursor-pointer overflow-hidden rounded-t-xl bg-subtle"
                  >
                    {cam.last_snapshot_url && brokenImgUrls[cam.id] !== cam.last_snapshot_url ? (
                      <>
                        <img
                          src={cam.last_snapshot_url}
                          alt={cam.name}
                          loading="lazy"
                          decoding="async"
                          onError={() =>
                            setBrokenImgUrls((prev) => ({
                              ...prev,
                              [cam.id]: cam.last_snapshot_url,
                            }))
                          }
                          className="h-full w-full object-cover transition-transform duration-300 ease-out-expo group-hover:scale-[1.015]"
                        />
                        <div
                          aria-hidden="true"
                          className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/75 via-black/15 to-black/35"
                        />
                      </>
                    ) : (
                      <div className="flex h-full flex-col items-center justify-center gap-1.5 bg-subtle text-muted">
                        <VideoOff className="h-5 w-5 opacity-70" strokeWidth={1.6} />
                        <span className="text-xs">Chưa có ảnh mới</span>
                      </div>
                    )}

                    {/* Top status chips */}
                    <div className="absolute left-2.5 right-2.5 top-2.5 flex flex-wrap items-center gap-1.5">
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-black/55 px-2 py-0.5 text-[10px] font-semibold text-white backdrop-blur-sm tabular-nums">
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${
                            cam.is_offline
                              ? 'bg-[#F87171]'
                              : cam.is_active
                                ? 'bg-[#4ADE80]'
                                : 'bg-zinc-400'
                          }`}
                        />
                        <span>{cam.is_offline ? 'OFFLINE' : cam.is_active ? 'ONLINE' : 'TẮT'}</span>
                      </span>
                      <span className="rounded-full bg-black/55 px-2 py-0.5 text-[10px] font-medium text-white/90 backdrop-blur-sm tabular-nums">
                        {age.label}
                      </span>
                      {cam.package_state === 'present' && <Badge tone="warn">Kiện hàng</Badge>}
                      {cam.package_state === 'missing_alert' && <Badge tone="danger">Mất hàng</Badge>}
                      {camMaintMins > 0 && <Badge tone="warn">Bảo trì {camMaintMins}p</Badge>}
                      {snoozeMins > 0 && <Badge tone="warn">Snooze {snoozeMins}p</Badge>}
                      {driftWarn && <Badge tone="warn">Lệch giờ</Badge>}
                    </div>

                    {/* Bottom Scrim Overlay: Camera Name + Location */}
                    <div className="absolute inset-x-0 bottom-0 flex items-end justify-between gap-2 px-3 py-2.5">
                      <div className="min-w-0">
                        <div className="truncate text-sm font-semibold text-white drop-shadow-sm">
                          {cam.name}
                        </div>
                        <div className="truncate text-[11px] text-white/80">
                          {cam.group_name ? `${cam.group_name} • ` : ''}
                          {cam.location || cam.id}
                          {cam.roi_polygons?.length > 0 ? ` • ${cam.roi_polygons.length} vùng` : ''}
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Clean Compact Footer Action Bar */}
                  <div className="flex items-center justify-between gap-2 px-3 py-2.5">
                    <div className="flex items-center gap-1.5">
                      <Button
                        variant="subtle"
                        size="xs"
                        onClick={() => onSnoozeCamera(cam.id, snoozeMins > 0 ? 0 : 15)}
                      >
                        <BellOff className="h-3 w-3" />
                        <span>{snoozeMins > 0 ? 'Bật lại' : '15p'}</span>
                      </Button>
                      {isAdmin && (
                        <Button
                          variant={cam.fall_detection_enabled ? 'primary' : 'subtle'}
                          size="xs"
                          onClick={() => onToggleFall(cam)}
                          title="Bật/tắt phát hiện té ngã F10"
                        >
                          F10
                        </Button>
                      )}
                    </div>

                    {isAdmin && (
                      <div className="relative flex items-center gap-1.5">
                        <Button variant="secondary" size="xs" onClick={() => onOpenRoi(cam)}>
                          <Pentagon className="h-3 w-3" />
                          <span>Vẽ vùng</span>
                        </Button>
                        <button
                          type="button"
                          disabled={camActionBusyId === cam.id}
                          onClick={() => setOpenCamMenuId(menuOpen ? null : cam.id)}
                          aria-label="Thao tác nhanh camera"
                          className="pressable flex h-8 w-8 items-center justify-center rounded-[8px] border border-line bg-surface text-muted hover:border-strong hover:text-ink"
                        >
                          <MoreVertical className="h-3.5 w-3.5" />
                        </button>

                        {menuOpen && (
                          <div className="anim-scale-in absolute bottom-full right-0 z-30 mb-1.5 w-44 rounded-xl border border-line bg-surface p-1.5 shadow-elevated space-y-0.5 text-xs">
                            <button
                              type="button"
                              onClick={() => handleQuickRefOrMaint(cam, 'reference')}
                              className="flex min-h-[34px] w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-ink hover:bg-subtle"
                            >
                              <Crosshair className="h-3.5 w-3.5 text-accent-text" />
                              <span>Đặt góc chuẩn</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setOpenCamMenuId(null);
                                onOpenRoi(cam);
                              }}
                              className="flex min-h-[34px] w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-ink hover:bg-subtle"
                            >
                              <Pentagon className="h-3.5 w-3.5 text-muted" />
                              <span>Vẽ vùng ROI</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => handleQuickRefOrMaint(cam, 'maint_1h')}
                              className="flex min-h-[34px] w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-ink hover:bg-subtle"
                            >
                              <Wrench className="h-3.5 w-3.5 text-muted" />
                              <span>{camMaintMins > 0 ? 'Tắt bảo trì' : 'Bảo trì 1h'}</span>
                            </button>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </Card>
              );
            })}
          </div>
        )}
      </section>

      {/* 5. Attention List (hairline dividers instead of nested cards) */}
      <Card padding="p-0" className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
          <div>
            <h2 className="text-base font-semibold text-ink">
              Sự kiện cần chú ý ngay ({attentionEvents.length})
            </h2>
            <p className="text-xs text-muted">
              Các cảnh báo RED / YELLOW / Té ngã chưa được xác nhận xử lý
            </p>
          </div>
          <Button variant="secondary" size="sm" onClick={() => onNavigate('timeline', { resetFilters: true })}>
            <span>Xem sự kiện</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        </div>

        {attentionEvents.length === 0 ? (
          <div className="p-4 sm:p-5">
            <EmptyState
              icon={CheckCircle2}
              title="Nhà cửa đang yên ổn"
              description="Không có cảnh báo Đỏ / Vàng / Té ngã nào chưa xử lý."
            />
          </div>
        ) : (
          <div className="divide-y divide-line">
            {attentionEvents.slice(0, 8).map((ev) => (
              <div
                key={ev.id}
                className="flex flex-col gap-3 px-4 py-3.5 transition-colors hover:bg-subtle/60 sm:px-5 md:flex-row md:items-center md:justify-between"
              >
                <div
                  onClick={() => onNavigate('timeline', { eventId: ev.id, cameraId: ev.camera_id })}
                  className="flex min-w-0 flex-1 cursor-pointer items-start gap-3"
                >
                  <img
                    src={ev.thumbnail_url || ev.annotated_image_url}
                    alt={`Event ${ev.id}`}
                    loading="lazy"
                    decoding="async"
                    onError={(e) => {
                      e.currentTarget.style.display = 'none';
                    }}
                    className="h-14 w-20 sm:h-12 sm:w-16 shrink-0 rounded-lg border border-line object-cover bg-subtle"
                  />
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge
                        dot
                        tone={ev.alert_level === 'RED' || ev.fall_detected ? 'danger' : 'warn'}
                      >
                        {getAlertLabel(ev.alert_level, ev.fall_detected, uiProfile)}
                      </Badge>
                      <span className="truncate text-xs font-semibold text-ink">
                        {ev.camera_name}
                      </span>
                      <span className="text-[11px] text-caption tabular-nums">
                        #{ev.id} • {formatTimeVN(ev.created_at)} (VN)
                      </span>
                    </div>
                    <div className="line-clamp-2 text-xs font-medium text-secondary leading-snug">
                      {formatFriendlyEvent(ev, uiProfile)}
                    </div>
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-2">
                  <Button
                    size="xs"
                    variant="success"
                    className="flex-1 md:flex-none"
                    onClick={() => onQuickActionEvent(ev.id, 'ack')}
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    <span>An toàn</span>
                  </Button>
                  <Button
                    size="xs"
                    variant="secondary"
                    className="flex-1 md:flex-none"
                    onClick={() => onQuickActionEvent(ev.id, 'false_positive')}
                  >
                    <AlertOctagon className="h-3.5 w-3.5" />
                    <span>Báo nhầm</span>
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
