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
} from 'lucide-react';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import EmptyState from './ui/EmptyState';
import AnimatedNumber from './ui/AnimatedNumber';
import SegmentedControl from './ui/SegmentedControl';
import HoldSosButton from './ui/HoldSosButton';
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

/** Build smooth cubic Bezier SVG path through data points */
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

export default function CommandCenter({
  user,
  status,
  cameras,
  recentEvents,
  todayHourly = [],
  sseConnected = false,
  isAdmin,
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

  const nowMs = Date.now();
  const todayStr = getVNDateKey(new Date());
  const todayEvents = useMemo(
    () => recentEvents.filter((e) => getVNDateKey(e.created_at) === todayStr),
    [recentEvents, todayStr]
  );

  const redToday = todayEvents.filter((e) => e.alert_level === 'RED').length;
  const fallToday = todayEvents.filter((e) => e.fall_detected).length;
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
          (e.alert_level === 'RED' || e.alert_level === 'YELLOW' || e.fall_detected)
      ),
    [recentEvents]
  );

  const sysMaintMins = remainingMinutesFromUtc(status?.maintenance_until, nowMs);

  // Build 24h normalized series from real todayHourly API data
  const chartSeries = useMemo(() => {
    const map = new Map();
    todayHourly.forEach((h) => map.set(h.hour, h));
    const hours = [];
    for (let h = 0; h < 24; h += 1) {
      const row = map.get(h) || { hour: h, count: 0, red: 0 };
      const val =
        chartTab === 'red'
          ? row.red || 0
          : chartTab === 'peaks'
            ? (row.count || 0) > 0
              ? row.count
              : 0
            : row.count || 0;
      hours.push({
        hour: h,
        count: row.count || 0,
        red: row.red || 0,
        val,
      });
    }
    if (chartTab === 'peaks') {
      // Compress to 12 two-hour peak buckets for readability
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
  }, [todayHourly, chartTab]);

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

  // Build 3x4 Risk Distribution Matrix from real todayEvents (VN +07:00)
  const matrixRows = useMemo(() => {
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
  }, [todayEvents]);

  const getMatrixCellStyle = (rowKey, count) => {
    if (count === 0) {
      return {
        backgroundColor: 'var(--risk-safe-bg)',
        color: 'var(--risk-safe-fg)',
        borderColor: 'var(--risk-safe-border)',
      };
    }
    if (rowKey === 'green') {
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

  return (
    <div className="space-y-6">
      {/* 1. Welcome Header Row */}
      <div className="flex flex-wrap items-start justify-between gap-3 sm:gap-4">
        <div className="min-w-0">
          <h1 className="text-[22px] sm:text-[28px] font-semibold tracking-[-0.02em] text-ink leading-tight">
            Chào mừng trở lại, {user?.username || 'Admin'}
          </h1>
          <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-muted">
            <span className="capitalize">{formatFullDateVN(new Date())}</span>
            <span className="text-caption hidden sm:inline">•</span>
            <span className="tabular-nums text-[11px] sm:text-xs">
              {(status?.db_backend || 'sqlite').toUpperCase()} ({status?.avg_query_ms ?? 0}ms) • Queue{' '}
              {status?.ai_queue_active ?? 0}/{status?.ai_queue_max ?? 30} • RAM{' '}
              {status?.ram_used_mb ?? 0}/{status?.ram_total_mb ?? 0} MB • Đĩa{' '}
              {status?.disk_free_percent ?? 100}%
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => onRefresh && onRefresh()}
            title="Làm mới dữ liệu"
            aria-label="Làm mới dữ liệu"
            className="flex h-10 w-10 sm:h-9 sm:w-9 items-center justify-center rounded-[10px] border border-strong bg-surface text-ink hover:bg-subtle"
          >
            <RefreshCw className="h-4 w-4" strokeWidth={1.75} />
          </button>

          <button
            type="button"
            onClick={() => onOpenWallboard && onOpenWallboard()}
            title="Mở Wallboard TV"
            aria-label="Mở Wallboard TV"
            className="flex h-10 w-10 sm:h-9 sm:w-9 items-center justify-center rounded-[10px] border border-strong bg-surface text-ink hover:bg-subtle"
          >
            <Maximize2 className="h-4 w-4" strokeWidth={1.75} />
          </button>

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
            <button
              type="button"
              onClick={() => setMaintOpen((o) => !o)}
              title="Bảo trì toàn nhà"
              className={`inline-flex h-10 sm:h-9 items-center gap-1.5 rounded-[10px] border px-3 text-xs font-medium transition-colors ${
                maintOpen
                  ? 'border-ink bg-elevated text-ink'
                  : 'border-strong bg-surface text-ink hover:bg-subtle'
              }`}
            >
              <Wrench className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span className="hidden sm:inline">Bảo trì</span>
            </button>
          )}
        </div>
      </div>

      {/* Wave 3 Quick Mode Delay / Guest Temporary / Panic Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-line bg-surface px-4 py-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-medium text-muted mr-1">Chuyển nhanh:</span>
          {onSetModeWithOptions && (
            <>
              <Button
                size="xs"
                variant="secondary"
                onClick={() => onSetModeWithOptions('away', { delaySeconds: 30 })}
              >
                Rời nhà (Đếm ngược 30s)
              </Button>
              <Button
                size="xs"
                variant="secondary"
                onClick={() =>
                  onSetModeWithOptions('guest', {
                    revertAfterMinutes: 180,
                    revertToMode: 'home',
                  })
                }
              >
                Có khách 3h
              </Button>
              <Button
                size="xs"
                variant="secondary"
                onClick={() => onSetModeWithOptions('vacation', { delaySeconds: 60 })}
              >
                Vắng dài ngày (60s)
              </Button>
            </>
          )}
        </div>
        {onTriggerPanic && (
          <HoldSosButton compact onTrigger={() => onTriggerPanic('Tổng quan SOS')} />
        )}
      </div>

      {/* Inline Maintenance Quick Bar (when toggled or active) */}
      {(maintOpen || sysMaintMins > 0) && (
        <div className="animate-fade-slide-up flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-subtle px-4 py-3 text-xs">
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
              <div className="flex w-full sm:w-auto flex-wrap items-center gap-1.5">
                <input
                  type="text"
                  placeholder="Ghi chú (vd: Thợ điện)"
                  value={maintNote}
                  onChange={(e) => setMaintNote(e.target.value)}
                  className="min-h-[40px] sm:min-h-[32px] w-full sm:w-44 rounded-[8px] border border-strong bg-surface px-2.5 text-xs text-ink"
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

      {/* 2. KPI Row — 4 Spacious Monochrome Cards */}
      <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        <Card
          interactive
          style={{ '--stagger-delay': '0ms' }}
          className="animate-stagger-item flex flex-col justify-between p-4 sm:p-5"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="text-[26px] sm:text-[34px] font-semibold leading-none tracking-[-0.02em] text-ink tabular-nums">
              <AnimatedNumber value={onlineCams} />/{activeCams}
            </div>
            <Camera className="h-[18px] w-[18px] shrink-0 text-muted" strokeWidth={1.65} />
          </div>
          <div className="mt-4 sm:mt-6">
            <div className="text-xs font-medium text-muted">Camera hoạt động</div>
            <div className="mt-0.5 truncate text-[11px] text-caption tabular-nums">
              {cameras.length} thiết bị • Đĩa {status?.disk_free_gb ?? 0} GB
            </div>
          </div>
        </Card>

        <Card
          interactive
          style={{ '--stagger-delay': '30ms' }}
          className="animate-stagger-item flex flex-col justify-between p-4 sm:p-5"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="text-[26px] sm:text-[34px] font-semibold leading-none tracking-[-0.02em] text-ink tabular-nums">
              <AnimatedNumber value={redToday} />
            </div>
            <ShieldAlert className="h-[18px] w-[18px] shrink-0 text-muted" strokeWidth={1.65} />
          </div>
          <div className="mt-4 sm:mt-6">
            <div className="text-xs font-medium text-muted">Cảnh báo đỏ hôm nay</div>
            <div className="mt-0.5 truncate text-[11px] text-caption tabular-nums">
              {fallToday} nghi vấn té ngã (F10)
            </div>
          </div>
        </Card>

        <Card
          interactive
          style={{ '--stagger-delay': '60ms' }}
          className="animate-stagger-item flex flex-col justify-between p-4 sm:p-5"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="text-[26px] sm:text-[34px] font-semibold leading-none tracking-[-0.02em] text-ink tabular-nums">
              <AnimatedNumber value={attentionEvents.length} />
            </div>
            <Clock className="h-[18px] w-[18px] shrink-0 text-muted" strokeWidth={1.65} />
          </div>
          <div className="mt-4 sm:mt-6">
            <div className="text-xs font-medium text-muted">Cần xử lý ngay</div>
            <div className="mt-0.5 truncate text-[11px] text-caption tabular-nums">
              {todayEvents.length} sự kiện hôm nay
            </div>
          </div>
        </Card>

        <Card
          interactive
          style={{ '--stagger-delay': '90ms' }}
          className="animate-stagger-item flex flex-col justify-between p-4 sm:p-5"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="text-[26px] sm:text-[34px] font-semibold leading-none tracking-[-0.02em] text-ink tabular-nums">
              <AnimatedNumber value={status?.vision_daily_calls ?? 0} />
            </div>
            <Sparkles className="h-[18px] w-[18px] shrink-0 text-muted" strokeWidth={1.65} />
          </div>
          <div className="mt-4 sm:mt-6">
            <div className="text-xs font-medium text-muted">Lượt Quản gia AI</div>
            <div className="mt-0.5 truncate text-[11px] text-caption tabular-nums">
              Hạn mức /{status?.vision_max_daily_calls ?? 200} • {status?.vision_provider || 'mock'}
            </div>
          </div>
        </Card>
      </div>

      {/* 3. Middle Analytics Row (~55% Left Hatched Line Chart / ~45% Right Risk Matrix) */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left Card: Activity Trend on Diagonal-Hatched Flat Color Zones */}
        <Card className="lg:col-span-7 flex flex-col justify-between p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-ink">
                Nhịp hoạt động hôm nay (0h–23h)
              </h2>
              <p className="text-[11px] text-muted">
                Bấm vào điểm giờ trên biểu đồ để lọc nhanh Timeline tương ứng
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('analytics')}
              title="Mở Phân tích chi tiết"
              aria-label="Mở Phân tích chi tiết"
              className="flex h-8 w-8 items-center justify-center rounded-[8px] border border-line bg-surface text-muted hover:border-strong hover:text-ink"
            >
              <ArrowUpRight className="h-4 w-4" />
            </button>
          </div>

          <div className="sm:hidden">
            <SegmentedControl
              options={CHART_TABS}
              value={chartTab}
              onChange={setChartTab}
              scrollable
              className="w-full"
            />
          </div>
          <div className="hidden sm:block">
            <SegmentedControl
              options={CHART_TABS}
              value={chartTab}
              onChange={setChartTab}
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

              {/* Two Diagonal-Hatched Background Zones (Daylight Alert vs Calm Window) */}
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

              {/* Subtle Horizontal Hairlines */}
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

              {/* Smooth Trend Line */}
              {linePath && (
                <path
                  d={linePath}
                  fill="none"
                  style={{ stroke: 'var(--chart-line)' }}
                  strokeWidth="2.1"
                  strokeLinecap="round"
                />
              )}

              {/* Hovered Guide + Dot */}
              {activePoint && (
                <>
                  <line
                    x1={activePoint.x}
                    y1={padT}
                    x2={activePoint.x}
                    y2={padT + plotH}
                    style={{ stroke: 'var(--chart-line)' }}
                    strokeOpacity="0.25"
                    strokeDasharray="3 3"
                  />
                  <circle
                    cx={activePoint.x}
                    cy={activePoint.y}
                    r="4.5"
                    style={{ fill: 'var(--chart-dot-fill)', stroke: 'var(--chart-line)' }}
                    strokeWidth="2.1"
                  />
                </>
              )}

              {/* X-Axis Hour Labels */}
              {svgPoints.map((pt, i) =>
                (chartTab === 'peaks' || i % 4 === 0 || i === svgPoints.length - 1) ? (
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

              {/* Interactive Hit Targets */}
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
                    onClick={() => onNavigate('timeline', { hour: pt.hour })}
                  />
                );
              })}
            </svg>

            {/* Floating Tooltip */}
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
                  <span className="ml-1 font-semibold text-[#991B1B] dark:text-[#FCA5A5]">
                    ({activePoint.red} RED)
                  </span>
                )}
              </div>
            )}
          </div>
        </Card>

        {/* Right Card: Inherent Alert Level Matrix (Flat Rounded Color Tiles) */}
        <Card className="lg:col-span-5 flex flex-col justify-between p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-ink">
                Phân bố mức cảnh báo hôm nay
              </h2>
              <p className="text-[11px] text-muted">
                Tổng hợp theo giờ Asia/Ho_Chi_Minh từ sự kiện thực tế
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('timeline')}
              title="Mở Nhật ký sự kiện"
              aria-label="Mở Nhật ký sự kiện"
              className="flex h-8 w-8 items-center justify-center rounded-[8px] border border-line bg-surface text-muted hover:border-strong hover:text-ink"
            >
              <ArrowUpRight className="h-4 w-4" />
            </button>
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
                      onClick={() => count > 0 && onNavigate('timeline')}
                      style={getMatrixCellStyle(row.key, count)}
                      title={`${row.label} (${BUCKETS[colIdx].label}): ${count} sự kiện`}
                      className={`flex h-11 sm:h-12 items-center justify-center rounded-xl border text-sm font-semibold tabular-nums transition-transform duration-150 ${
                        count > 0 ? 'cursor-pointer hover:scale-[1.03]' : 'cursor-default'
                      }`}
                    >
                      {count}
                    </button>
                  ))}
                </div>
              </div>
            ))}

            {/* X-axis Bucket Headers */}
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

      {/* 4. Camera 16:9 Grid */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-ink">Camera giám sát (16:9)</h2>
            <p className="text-xs text-muted">
              Ảnh mới nhất từ FTP/HTTP • Bật nhanh F10 (Té ngã), Snooze 15p hoặc chỉnh vùng ROI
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
                    className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                      active
                        ? 'border-ink bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)]'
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

              return (
                <Card
                  key={cam.id}
                  interactive
                  className={`group overflow-hidden p-0 ${
                    hasActiveRed ? 'border-[#E95D3A]/80' : ''
                  }`}
                >
                  <div
                    onClick={() => onNavigate('timeline', { cameraId: cam.id })}
                    className="relative aspect-video cursor-pointer overflow-hidden bg-subtle"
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
                          className="h-full w-full object-cover transition-transform duration-300 ease-out-expo group-hover:scale-[1.02]"
                        />
                        <div
                          aria-hidden="true"
                          className="pointer-events-none absolute inset-0 bg-gradient-to-b from-black/45 via-transparent to-black/35"
                        />
                      </>
                    ) : (
                      <div className="flex h-full flex-col items-center justify-center gap-1.5 bg-subtle text-muted">
                        <VideoOff className="h-5 w-5 opacity-70" strokeWidth={1.6} />
                        <span className="text-xs">Chưa có ảnh mới</span>
                      </div>
                    )}

                    <div className="absolute left-2.5 top-2.5 flex flex-wrap gap-1.5">
                      <Badge tone={cam.is_offline ? 'red' : cam.is_active ? 'green' : 'neutral'}>
                        {cam.is_offline ? 'Offline' : cam.is_active ? 'Online' : 'Tắt'}
                      </Badge>
                      <Badge tone={age.stale ? 'yellow' : 'neutral'}>{age.label}</Badge>
                      {cam.package_state === 'present' && <Badge tone="yellow">📦 Có kiện hàng</Badge>}
                      {cam.package_state === 'picked_up' && <Badge tone="green">📦 Đã nhận</Badge>}
                      {cam.package_state === 'missing_alert' && <Badge tone="red">📦 MẤT HÀNG</Badge>}
                      {camMaintMins > 0 && <Badge tone="yellow">Bảo trì {camMaintMins}p</Badge>}
                      {snoozeMins > 0 && <Badge tone="yellow">Snooze {snoozeMins}p</Badge>}
                      {driftWarn && <Badge tone="peach">Lệch giờ</Badge>}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 p-3.5">
                    <div className="min-w-0">
                      <div className="truncate text-sm font-semibold text-ink">{cam.name}</div>
                      <div className="truncate text-[11px] text-muted">
                        {cam.group_name ? `${cam.group_name} • ` : ''}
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
                            <Pentagon className="h-3 w-3" />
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
      </section>

      {/* 5. Bottom Controls-Style Attention Table */}
      <Card className="p-0 overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
          <div>
            <h2 className="text-base font-semibold text-ink">
              Sự kiện cần chú ý ngay ({attentionEvents.length})
            </h2>
            <p className="text-xs text-muted">
              Các cảnh báo RED / YELLOW / Té ngã chưa được xác nhận xử lý
            </p>
          </div>
          <Button variant="secondary" size="sm" onClick={() => onNavigate('timeline')}>
            <span>Xem sự kiện</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        </div>

        {attentionEvents.length === 0 ? (
          <div className="flex flex-col items-center justify-center gap-1.5 py-12 text-center">
            <CheckCircle2 className="h-7 w-7 text-[#34D399]" />
            <div className="text-sm font-semibold text-ink">Nhà cửa đang yên ổn</div>
            <div className="text-xs text-muted">
              Không có cảnh báo Đỏ / Vàng / Té ngã nào chưa xử lý.
            </div>
          </div>
        ) : (
          <>
            {/* Mobile Compact Cards (no horizontal table scrolling) */}
            <div className="divide-y divide-line md:hidden">
              {attentionEvents.slice(0, 8).map((ev) => (
                <div key={`m-${ev.id}`} className="p-3.5 space-y-2.5 text-xs">
                  <div
                    onClick={() => onNavigate('timeline', { cameraId: ev.camera_id })}
                    className="flex cursor-pointer items-start gap-3"
                  >
                    <img
                      src={ev.thumbnail_url || ev.annotated_image_url}
                      alt={`Event ${ev.id}`}
                      loading="lazy"
                      decoding="async"
                      onError={(e) => {
                        e.currentTarget.style.display = 'none';
                      }}
                      className="h-14 w-20 shrink-0 rounded-lg border border-line object-cover bg-subtle"
                    />
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <span className="truncate font-semibold text-ink">{ev.camera_name}</span>
                        <Badge tone={ev.alert_level === 'RED' || ev.fall_detected ? 'red' : 'yellow'}>
                          {ev.fall_detected ? 'TÉ NGÃ' : ev.alert_level}
                        </Badge>
                      </div>
                      <div className="line-clamp-2 text-secondary leading-snug">
                        {ev.ai_description || ev.notes}
                      </div>
                      <div className="text-[11px] text-caption tabular-nums">
                        #{ev.id} • {formatTimeVN(ev.created_at)} (VN)
                      </div>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      size="xs"
                      variant="success"
                      className="flex-1"
                      onClick={() => onQuickActionEvent(ev.id, 'ack')}
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      <span>An toàn</span>
                    </Button>
                    <Button
                      size="xs"
                      variant="secondary"
                      className="flex-1"
                      onClick={() => onQuickActionEvent(ev.id, 'false_positive')}
                    >
                      <AlertOctagon className="h-3.5 w-3.5" />
                      <span>Báo nhầm</span>
                    </Button>
                  </div>
                </div>
              ))}
            </div>

            {/* Desktop Table */}
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-line bg-subtle/60 text-[11px] font-semibold uppercase tracking-[0.05em] text-caption">
                  <tr>
                    <th className="py-3 pl-5 pr-3">Sự kiện & Mô tả</th>
                    <th className="py-3 px-3">Camera</th>
                    <th className="py-3 px-3">Giờ (VN)</th>
                    <th className="py-3 px-3">Mức độ</th>
                    <th className="py-3 pl-3 pr-5 text-right">Thao tác</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {attentionEvents.slice(0, 8).map((ev) => (
                    <tr key={ev.id} className="hover:bg-subtle/60 transition-colors">
                      <td className="py-3 pl-5 pr-3">
                        <div
                          onClick={() => onNavigate('timeline', { cameraId: ev.camera_id })}
                          className="flex cursor-pointer items-center gap-3"
                        >
                          <img
                            src={ev.thumbnail_url || ev.annotated_image_url}
                            alt={`Event ${ev.id}`}
                            loading="lazy"
                            decoding="async"
                            onError={(e) => {
                              e.currentTarget.style.display = 'none';
                            }}
                            className="h-11 w-16 shrink-0 rounded-lg border border-line object-cover bg-subtle"
                          />
                          <div className="min-w-0 max-w-md">
                            <div className="line-clamp-2 font-medium text-ink">
                              {ev.ai_description || ev.notes}
                            </div>
                            <div className="text-[11px] text-caption tabular-nums">#{ev.id}</div>
                          </div>
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-3 font-medium text-secondary">
                        {ev.camera_name}
                      </td>
                      <td className="whitespace-nowrap px-3 text-muted tabular-nums">
                        {formatTimeVN(ev.created_at)}
                      </td>
                      <td className="whitespace-nowrap px-3">
                        <Badge tone={ev.alert_level === 'RED' || ev.fall_detected ? 'red' : 'yellow'}>
                          {ev.fall_detected ? 'TÉ NGÃ' : ev.alert_level}
                        </Badge>
                      </td>
                      <td className="whitespace-nowrap py-3 pl-3 pr-5 text-right">
                        <div className="inline-flex items-center gap-1.5">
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
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
