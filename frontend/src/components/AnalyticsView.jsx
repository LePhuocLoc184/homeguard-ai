import React, { useState, useEffect } from 'react';
import { BarChart3, Clock, AlertTriangle, Sparkles } from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Button from './ui/Button';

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
          <h2 className="text-base font-semibold text-ink">
            Phân tích hoạt động & Hiệu năng AI
          </h2>
          <p className="text-xs text-muted">
            Thống kê theo múi giờ Asia/Ho_Chi_Minh từ dữ liệu SQLite.
          </p>
        </div>
        <div className="flex gap-1.5">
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
        </div>
      </div>

      {!data || loading ? (
        <Card className="py-16 text-center text-sm text-muted">
          Đang tổng hợp dữ liệu phân tích...
        </Card>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <Card>
              <div className="flex items-center justify-between text-xs text-muted">
                <span>Tổng sự kiện ({days} ngày)</span>
                <BarChart3 className="h-4 w-4 text-indigo-400" />
              </div>
              <div className="mt-1 text-2xl font-bold text-ink tabular-nums">{data.total_events}</div>
            </Card>
            <Card>
              <div className="flex items-center justify-between text-xs text-muted">
                <span>Độ trễ Vision LLM TB</span>
                <Sparkles className="h-4 w-4 text-purple-400" />
              </div>
              <div className="mt-1 text-2xl font-bold text-ink tabular-nums">
                {data.avg_vision_latency_ms} ms
              </div>
              <div className="text-[11px] text-muted tabular-nums">
                {data.vision_calls_in_window} lượt phân tích
              </div>
            </Card>
            <Card>
              <div className="flex items-center justify-between text-xs text-muted">
                <span>Camera có báo nhầm</span>
                <AlertTriangle className="h-4 w-4 text-amber-400" />
              </div>
              <div className="mt-1 text-2xl font-bold text-ink tabular-nums">
                {data.camera_false_positive_rates.filter((c) => c.false_positive > 0).length}
              </div>
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {/* 0-23h hourly distribution */}
            <Card className="space-y-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-ink">
                <Clock className="h-4 w-4 text-sky-400" />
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
                          className="w-full rounded-t bg-indigo-500/80 transition-all group-hover:bg-indigo-400"
                          style={{ height: `${Math.max(pct, h.count > 0 ? 6 : 2)}%` }}
                        />
                      </div>
                      <span className="text-[9px] text-muted tabular-nums">
                        {h.hour % 3 === 0 ? h.hour : ''}
                      </span>
                    </div>
                  );
                })}
              </div>
            </Card>

            {/* Daily stacked bar chart */}
            <Card className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-sm font-semibold text-ink">
                  Phân bổ RED / YELLOW / GREEN theo ngày
                </span>
                <div className="flex gap-2 text-[10px]">
                  <span className="text-rose-400">● RED</span>
                  <span className="text-amber-400">● YELLOW</span>
                  <span className="text-emerald-400">● GREEN</span>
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
                          className="flex w-full flex-col overflow-hidden rounded-t bg-slate-800/40"
                          style={{ height: `${Math.max(totalH, d.total > 0 ? 8 : 2)}%` }}
                        >
                          <div className="bg-rose-500" style={{ height: `${rPct}%` }} />
                          <div className="bg-amber-400" style={{ height: `${yPct}%` }} />
                          <div className="bg-emerald-500" style={{ height: `${gPct}%` }} />
                        </div>
                      </div>
                      <span className="text-[9px] text-muted tabular-nums">{d.date.slice(5)}</span>
                    </div>
                  );
                })}
              </div>
            </Card>
          </div>

          {/* False Positive Rate by Camera */}
          <Card className="space-y-3">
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
                    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800/60">
                      <div
                        className="h-full rounded-full bg-amber-500"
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
