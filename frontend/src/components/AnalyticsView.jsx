import React, { useState, useEffect } from 'react';
import { BarChart3, Clock, AlertTriangle, Sparkles, ShieldCheck, Printer } from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Button from './ui/Button';
import Badge from './ui/Badge';
import Skeleton from './ui/Skeleton';
import EmptyState from './ui/EmptyState';
import AnimatedNumber from './ui/AnimatedNumber';

export default function AnalyticsView() {
  const [days, setDays] = useState(7);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    setLoading(true);
    api
      .getAnalytics(days)
      .then(setData)
      .finally(() => setLoading(false));
  }, [days]);

  const maxHour = data
    ? Math.max(1, ...data.hourly_distribution.map((h) => h.count))
    : 1;
  const maxDay = data
    ? Math.max(1, ...data.daily_breakdown.map((d) => d.total))
    : 1;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-xs text-muted">
            Thống kê theo múi giờ Asia/Ho_Chi_Minh (đã loại bỏ sự kiện trong Thùng rác).
          </p>
        </div>
        <div className="no-print flex flex-wrap gap-1.5">
          {[7, 30].map((d) => (
            <Button
              key={d}
              size="sm"
              variant={days === d ? 'primary' : 'secondary'}
              onClick={() => setDays(d)}
            >
              {d} ngày
            </Button>
          ))}
          <Button size="sm" variant="secondary" onClick={() => window.print()}>
            <Printer className="h-3.5 w-3.5" />
            <span>In / Xuất PDF</span>
          </Button>
        </div>
      </div>

      {!data || loading ? (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <Skeleton className="h-28 w-full" />
            <Skeleton className="h-28 w-full" />
            <Skeleton className="h-28 w-full" />
          </div>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Skeleton className="h-60 w-full" />
            <Skeleton className="h-60 w-full" />
          </div>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <Card className="anim-slide-up flex flex-col justify-between">
              <div className="flex items-start justify-between">
                <div className="text-[30px] font-semibold leading-none text-ink tabular-nums">
                  <AnimatedNumber value={data.total_events} />
                </div>
                <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent-soft text-accent-text">
                  <BarChart3 className="h-4 w-4" strokeWidth={1.75} />
                </span>
              </div>
              <div className="mt-5 text-xs font-medium text-muted">
                Tổng sự kiện ({days} ngày)
              </div>
            </Card>
            <Card className="anim-slide-up flex flex-col justify-between">
              <div className="flex items-start justify-between">
                <div className="text-[30px] font-semibold leading-none text-ink tabular-nums">
                  <AnimatedNumber value={data.avg_vision_latency_ms} /> <span className="text-base font-medium text-muted">ms</span>
                </div>
                <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent-soft text-accent-text">
                  <Sparkles className="h-4 w-4" strokeWidth={1.75} />
                </span>
              </div>
              <div className="mt-5 flex items-center justify-between text-xs">
                <span className="font-medium text-muted">Độ trễ Vision LLM TB</span>
                <span className="text-[11px] text-caption tabular-nums">{data.vision_calls_in_window} lượt</span>
              </div>
            </Card>
            <Card className="anim-slide-up flex flex-col justify-between">
              <div className="flex items-start justify-between">
                <div className="text-[30px] font-semibold leading-none text-ink tabular-nums">
                  <AnimatedNumber
                    value={data.camera_false_positive_rates.filter((c) => c.false_positive > 0).length}
                  />
                </div>
                <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[var(--status-warn-soft)] text-[var(--status-warn)]">
                  <AlertTriangle className="h-4 w-4" strokeWidth={1.75} />
                </span>
              </div>
              <div className="mt-5 text-xs font-medium text-muted">
                Camera có báo nhầm
              </div>
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {/* 0-23h hourly distribution */}
            <Card className="print-card space-y-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-ink">
                <Clock className="h-4 w-4 text-accent-text" />
                <span>Mật độ sự kiện theo khung giờ (0h–23h)</span>
              </div>
              <div className="flex h-44 items-end gap-1 pt-4">
                {data.hourly_distribution.map((h) => {
                  const pct = Math.round((h.count / maxHour) * 100);
                  return (
                    <div key={h.hour} className="group flex flex-1 flex-col items-center gap-1">
                      <div className="relative flex h-32 w-full items-end">
                        <div
                          title={`${h.hour}:00 — ${h.count} sự kiện`}
                          className={`w-full rounded-t transition-opacity ${
                            h.count > 0
                              ? 'bg-accent opacity-85 group-hover:opacity-100'
                              : 'bg-elevated'
                          }`}
                          style={{ height: `${Math.max(pct, h.count > 0 ? 6 : 2)}%` }}
                        />
                      </div>
                      <span className="text-[9px] text-caption tabular-nums">
                        {h.hour % 3 === 0 ? h.hour : ''}
                      </span>
                    </div>
                  );
                })}
              </div>
            </Card>

            {/* Daily stacked bar chart */}
            <Card className="print-card space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-semibold text-ink">
                  Phân bổ RED / YELLOW / GREEN theo ngày
                </span>
                <div className="flex gap-2.5 text-[11px] font-medium">
                  <span className="text-[var(--status-danger)]">● RED</span>
                  <span className="text-[var(--status-warn)]">● YELLOW</span>
                  <span className="text-[var(--status-safe)]">● GREEN</span>
                </div>
              </div>
              <div className="flex h-44 items-end gap-1.5 pt-4 overflow-x-auto">
                {data.daily_breakdown.map((d) => {
                  const totalH = Math.round((d.total / maxDay) * 100);
                  const rPct = d.total ? (d.RED / d.total) * 100 : 0;
                  const yPct = d.total ? (d.YELLOW / d.total) * 100 : 0;
                  const gPct = d.total ? (d.GREEN / d.total) * 100 : 0;
                  return (
                    <div key={d.date} className="flex min-w-[14px] flex-1 flex-col items-center gap-1">
                      <div
                        title={`${d.date}: RED=${d.RED}, YELLOW=${d.YELLOW}, GREEN=${d.GREEN}`}
                        className="flex h-32 w-full items-end"
                      >
                        <div
                          className="flex w-full flex-col overflow-hidden rounded-t bg-elevated"
                          style={{ height: `${Math.max(totalH, d.total > 0 ? 8 : 2)}%` }}
                        >
                          <div className="bg-[#E95D3A]" style={{ height: `${rPct}%` }} />
                          <div className="bg-[#FACC15]" style={{ height: `${yPct}%` }} />
                          <div className="bg-[#34D399]" style={{ height: `${gPct}%` }} />
                        </div>
                      </div>
                      <span className="text-[9px] text-caption tabular-nums">{d.date.slice(5)}</span>
                    </div>
                  );
                })}
              </div>
            </Card>
          </div>

          {/* Camera Reliability Score */}
          <Card className="print-card p-5 space-y-3">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-muted" />
              <h3 className="text-sm font-semibold text-ink">
                Điểm Tin Cậy Camera (Camera Reliability Score)
              </h3>
            </div>
            {!data.camera_reliability?.length ? (
              <p className="text-xs text-muted">Chưa có camera nào.</p>
            ) : (
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {data.camera_reliability.map((cam) => {
                  const tone =
                    cam.reliability_score >= 85
                      ? 'green'
                      : cam.reliability_score >= 60
                        ? 'yellow'
                        : 'red';
                  const bar =
                    cam.reliability_score >= 85
                      ? 'bg-[#34D399]'
                      : cam.reliability_score >= 60
                        ? 'bg-[#FACC15]'
                        : 'bg-[#E95D3A]';
                  return (
                    <div
                      key={cam.camera_id}
                      className="rounded-xl border border-line bg-subtle/60 p-3.5 space-y-2 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-ink">{cam.camera_name}</span>
                        <Badge tone={tone}>{cam.reliability_score}/100</Badge>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
                        <div className={`h-full ${bar}`} style={{ width: `${cam.reliability_score}%` }} />
                      </div>
                      <div className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-muted tabular-nums">
                        <span>Uptime: {cam.uptime_pct}%</span>
                        <span>Mất kết nối: {cam.offline_events} lần</span>
                        <span>Báo nhầm: {cam.false_positive_rate}%</span>
                        {cam.clock_drift_seconds !== null && cam.clock_drift_seconds !== undefined && (
                          <span>Lệch giờ: {cam.clock_drift_seconds}s</span>
                        )}
                      </div>
                      <p className="text-[11px] text-secondary">{cam.recommendation_vi}</p>
                    </div>
                  );
                })}
              </div>
            )}
          </Card>

          {/* False Positive Rate */}
          <Card className="print-card p-5 space-y-3">
            <h3 className="text-sm font-semibold text-ink">
              Tỉ lệ báo nhầm (False Positive) theo từng Camera
            </h3>
            {data.camera_false_positive_rates.length === 0 ? (
              <p className="text-xs text-muted">Chưa có dữ liệu sự kiện.</p>
            ) : (
              <div className="space-y-2.5">
                {data.camera_false_positive_rates.map((c) => (
                  <div key={c.camera_id} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="font-medium text-ink">{c.camera_name}</span>
                      <span className="text-muted tabular-nums">
                        {c.false_positive}/{c.total} ({c.false_positive_rate}%)
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-elevated">
                      <div
                        className="h-full rounded-full bg-[#FBB089]"
                        style={{ width: `${Math.min(100, c.false_positive_rate)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
