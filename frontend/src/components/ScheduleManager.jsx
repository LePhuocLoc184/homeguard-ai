import React, { useState, useEffect, useCallback } from 'react';
import { CalendarClock, Plus, Trash2, Power, Sparkles, Bell } from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Button from './ui/Button';
import Badge from './ui/Badge';

const DAYS = [
  { id: 0, label: 'T2' },
  { id: 1, label: 'T3' },
  { id: 2, label: 'T4' },
  { id: 3, label: 'T5' },
  { id: 4, label: 'T6' },
  { id: 5, label: 'T7' },
  { id: 6, label: 'CN' },
];

export default function ScheduleManager({ status, onStatusRefresh, isAdmin = true, onToast }) {
  const [schedules, setSchedules] = useState([]);
  const [name, setName] = useState('');
  const [targetMode, setTargetMode] = useState('night');
  const [triggerTime, setTriggerTime] = useState('23:00');
  const [days, setDays] = useState([0, 1, 2, 3, 4, 5, 6]);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const [visionProvider, setVisionProvider] = useState(status?.vision_provider || 'mock');
  const [visionModel, setVisionModel] = useState(status?.vision_model || 'gemini-2.5-flash');
  const [enableOnYellow, setEnableOnYellow] = useState(status?.vision_enable_on_yellow || false);
  const [digestEnabled, setDigestEnabled] = useState(status?.daily_digest_enabled ?? true);
  const [digestTime, setDigestTime] = useState(status?.daily_digest_time || '21:00');

  useEffect(() => {
    if (status) {
      setVisionProvider(status.vision_provider || 'mock');
      setVisionModel(status.vision_model || 'gemini-2.5-flash');
      setEnableOnYellow(Boolean(status.vision_enable_on_yellow));
      setDigestEnabled(Boolean(status.daily_digest_enabled));
      setDigestTime(status.daily_digest_time || '21:00');
    }
  }, [status]);

  const loadSchedules = useCallback(async () => {
    try {
      const data = await api.listSchedules();
      setSchedules(data);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    loadSchedules();
  }, [loadSchedules]);

  const toggleDay = (id) => {
    setDays((prev) =>
      prev.includes(id) ? prev.filter((d) => d !== id) : [...prev, id].sort()
    );
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      await api.createSchedule({
        name,
        target_mode: targetMode,
        trigger_time: triggerTime,
        days_of_week: days,
        is_enabled: true,
      });
      setName('');
      if (onToast) onToast('success', 'Đã thêm lịch tự động.');
      await loadSchedules();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const handleSaveVisionAndDigest = async () => {
    setError('');
    try {
      await api.updateSettings({
        vision_provider: visionProvider,
        vision_model: visionModel.trim() || 'gemini-2.5-flash',
        vision_enable_on_yellow: enableOnYellow,
        daily_digest_enabled: digestEnabled,
        daily_digest_time: digestTime,
      });
      if (onToast) onToast('success', 'Đã lưu cấu hình Vision LLM & Báo cáo ngày!');
      if (onStatusRefresh) await onStatusRefresh();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-6">
      {isAdmin && (
        <Card className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-muted" />
              <h2 className="text-base font-semibold text-ink">
                Cấu hình Vision LLM & Báo cáo hằng ngày
              </h2>
            </div>
            {status && (
              <span className="text-xs text-muted tabular-nums">
                Quota hôm nay: <strong className="text-ink">{status.vision_daily_calls}/{status.vision_max_daily_calls}</strong> •
                API Key: {status.vision_api_key_configured ? status.vision_api_key_masked : 'Chưa điền trong .env'}
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 items-end">
            <div>
              <label className="mb-1 block text-xs text-muted">Provider</label>
              <select
                value={visionProvider}
                onChange={(e) => setVisionProvider(e.target.value)}
                className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-xs text-ink"
              >
                <option value="mock">mock (Giả lập)</option>
                <option value="gemini">gemini (Google Gemini)</option>
                <option value="openai_compatible">openai_compatible</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs text-muted">Model ID</label>
              <input
                type="text"
                value={visionModel}
                onChange={(e) => setVisionModel(e.target.value)}
                className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-xs text-ink"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-muted">Giờ gửi Daily Digest</label>
              <div className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={digestEnabled}
                  onChange={(e) => setDigestEnabled(e.target.checked)}
                />
                <input
                  type="time"
                  value={digestTime}
                  onChange={(e) => setDigestTime(e.target.value)}
                  className="flex-1 rounded-xl border border-line bg-elevated px-3 py-2 text-xs text-ink"
                />
              </div>
            </div>
            <div className="flex items-center justify-between gap-2">
              <label className="flex items-center gap-2 text-xs text-ink">
                <input
                  type="checkbox"
                  checked={enableOnYellow}
                  onChange={(e) => setEnableOnYellow(e.target.checked)}
                />
                <span>LLM cho YELLOW</span>
              </label>
              <Button size="sm" onClick={handleSaveVisionAndDigest}>
                Lưu cài đặt
              </Button>
            </div>
          </div>
        </Card>
      )}

      <Card className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-xs text-ink">
          <CalendarClock className="h-4 w-4 text-muted" />
          <span>Múi giờ chạy lịch tự động: <strong>Asia/Ho_Chi_Minh</strong></span>
        </div>
        {isAdmin && (
          <label className="flex items-center gap-2 text-xs text-ink">
            <Bell className="h-3.5 w-3.5 text-muted" />
            <input
              type="checkbox"
              checked={status?.schedule_notify_telegram ?? true}
              onChange={async (e) => {
                await api.updateSettings({ schedule_notify_telegram: e.target.checked });
                if (onStatusRefresh) await onStatusRefresh();
              }}
            />
            <span>Báo Telegram khi lịch tự đổi chế độ</span>
          </label>
        )}
      </Card>

      {error && (
        <div className="rounded-xl border border-[#E95D3A]/45 bg-[#FEF2F2] px-4 py-2 text-xs text-[#991B1B] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5]">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {isAdmin && (
          <div className="lg:col-span-4">
            <Card>
              <form onSubmit={handleCreate} className="space-y-3.5">
                <h2 className="text-base font-semibold text-ink">Thêm lịch chuyển chế độ</h2>
                <div>
                  <label className="mb-1 block text-xs text-muted">Tên lịch *</label>
                  <input
                    type="text"
                    required
                    placeholder="VD: Bật Ngủ đêm"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                  />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="mb-1 block text-xs text-muted">Chế độ đích</label>
                    <select
                      value={targetMode}
                      onChange={(e) => setTargetMode(e.target.value)}
                      className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                    >
                      <option value="home">Ở nhà (home)</option>
                      <option value="away">Vắng nhà (away)</option>
                      <option value="night">Ngủ đêm (night)</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-xs text-muted">Giờ</label>
                    <input
                      type="time"
                      value={triggerTime}
                      onChange={(e) => setTriggerTime(e.target.value)}
                      className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                    />
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {DAYS.map((d) => (
                    <button
                      key={d.id}
                      type="button"
                      onClick={() => toggleDay(d.id)}
                      className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                        days.includes(d.id)
                          ? 'bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)]'
                          : 'border border-line bg-subtle text-muted'
                      }`}
                    >
                      {d.label}
                    </button>
                  ))}
                </div>
                <Button type="submit" disabled={submitting} className="w-full">
                  <Plus className="h-4 w-4" />
                  <span>Thêm lịch</span>
                </Button>
              </form>
            </Card>
          </div>
        )}

        <div className={`${isAdmin ? 'lg:col-span-8' : 'lg:col-span-12'} space-y-3`}>
          {schedules.map((s) => (
            <Card key={s.id} className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-lg font-bold text-ink tabular-nums">{s.trigger_time}</span>
                  <span className="text-sm font-semibold text-ink">{s.name}</span>
                  <Badge>→ {s.target_mode}</Badge>
                </div>
                <p className="mt-1 text-xs text-muted">
                  {s.days_of_week.map((d) => DAYS.find((x) => x.id === d)?.label).join(', ')}
                  {s.last_triggered_date ? ` • Chạy gần nhất: ${s.last_triggered_date}` : ''}
                </p>
              </div>
              {isAdmin && (
                <div className="flex items-center gap-2">
                  <Button
                    size="xs"
                    variant={s.is_enabled ? 'success' : 'secondary'}
                    onClick={async () => {
                      await api.updateSchedule(s.id, { is_enabled: !s.is_enabled });
                      await loadSchedules();
                    }}
                  >
                    <Power className="h-3.5 w-3.5" />
                  </Button>
                  <Button
                    size="xs"
                    variant="danger"
                    onClick={async () => {
                      await api.deleteSchedule(s.id);
                      await loadSchedules();
                    }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              )}
            </Card>
          ))}
        </div>
      </div>
    </div>
  );
}
