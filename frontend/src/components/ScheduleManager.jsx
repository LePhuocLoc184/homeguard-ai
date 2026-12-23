import React, { useState, useEffect, useCallback } from 'react';
import { CalendarClock, Plus, Trash2, Power, Sparkles } from 'lucide-react';
import { api } from '../api/client';

const DAYS = [
  { id: 0, label: 'T2' },
  { id: 1, label: 'T3' },
  { id: 2, label: 'T4' },
  { id: 3, label: 'T5' },
  { id: 4, label: 'T6' },
  { id: 5, label: 'T7' },
  { id: 6, label: 'CN' },
];

export default function ScheduleManager({ status, onStatusRefresh }) {
  const [schedules, setSchedules] = useState([]);
  const [name, setName] = useState('');
  const [targetMode, setTargetMode] = useState('night');
  const [triggerTime, setTriggerTime] = useState('23:00');
  const [days, setDays] = useState([0, 1, 2, 3, 4, 5, 6]);
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');
  const [submitting, setSubmitting] = useState(false);

  // Phase 3 Vision LLM settings
  const [visionProvider, setVisionProvider] = useState(status?.vision_provider || 'mock');
  const [visionModel, setVisionModel] = useState(status?.vision_model || 'gemini-2.5-flash');
  const [enableOnYellow, setEnableOnYellow] = useState(status?.vision_enable_on_yellow || false);

  useEffect(() => {
    if (status) {
      setVisionProvider(status.vision_provider || 'mock');
      setVisionModel(status.vision_model || 'gemini-2.5-flash');
      setEnableOnYellow(Boolean(status.vision_enable_on_yellow));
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
      await loadSchedules();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleNotify = async (checked) => {
    try {
      await api.updateSettings({ schedule_notify_telegram: checked });
      if (onStatusRefresh) await onStatusRefresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleSaveVision = async () => {
    setError('');
    setInfo('');
    try {
      await api.updateSettings({
        vision_provider: visionProvider,
        vision_model: visionModel.trim() || 'gemini-2.5-flash',
        vision_enable_on_yellow: enableOnYellow,
      });
      setInfo('Đã lưu cấu hình Vision LLM!');
      if (onStatusRefresh) await onStatusRefresh();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-6">
      {/* Phase 3 Vision LLM Settings */}
      <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-purple-400" />
            <h2 className="text-base font-semibold text-white">
              Cấu hình Vision LLM ("Quản gia AI" — F10, F11, F20)
            </h2>
          </div>
          {status && (
            <span className="text-xs text-slate-400">
              Quota hôm nay: <strong className="text-purple-300">{status.vision_daily_calls}/{status.vision_max_daily_calls}</strong> •
              API Key: {status.vision_api_key_configured ? `Đã cấu hình (${status.vision_api_key_masked})` : 'Chưa điền trong .env'}
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 items-end">
          <div>
            <label className="mb-1 block text-xs text-slate-300">Provider</label>
            <select
              value={visionProvider}
              onChange={(e) => setVisionProvider(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            >
              <option value="mock">mock (Giả lập không cần API key)</option>
              <option value="gemini">gemini (Google Gemini REST)</option>
              <option value="openai_compatible">openai_compatible (OpenAI/OpenRouter/Groq)</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-300">Model ID</label>
            <input
              type="text"
              value={visionModel}
              onChange={(e) => setVisionModel(e.target.value)}
              placeholder="vd: gemini-2.5-flash"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="flex items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={enableOnYellow}
                onChange={(e) => setEnableOnYellow(e.target.checked)}
              />
              <span>Gọi LLM cả cho YELLOW</span>
            </label>
            <button
              type="button"
              onClick={handleSaveVision}
              className="rounded-xl bg-purple-600 px-4 py-2 text-xs font-semibold text-white hover:bg-purple-500"
            >
              Lưu Vision
            </button>
          </div>
        </div>
      </section>

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex items-center gap-2 text-sm text-slate-200">
          <CalendarClock className="h-4 w-4 text-indigo-400" />
          <span>Múi giờ chạy lịch tự động: <strong>Asia/Ho_Chi_Minh</strong> (kiểm tra mỗi 30 giây)</span>
        </div>
        <label className="flex items-center gap-2 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={status?.schedule_notify_telegram ?? true}
            onChange={(e) => handleToggleNotify(e.target.checked)}
          />
          <span>Gửi thông báo Telegram khi lịch tự đổi chế độ</span>
        </label>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-300">
          {error}
        </div>
      )}
      {info && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-300">
          {info}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="lg:col-span-4">
          <form
            onSubmit={handleCreate}
            className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3.5"
          >
            <h2 className="text-base font-semibold text-white">
              Thêm lịch chuyển chế độ
            </h2>
            <div>
              <label className="mb-1 block text-xs text-slate-300">Tên lịch *</label>
              <input
                type="text"
                required
                placeholder="VD: Bật Ngủ đêm"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs text-slate-300">Chế độ đích</label>
                <select
                  value={targetMode}
                  onChange={(e) => setTargetMode(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                >
                  <option value="home">Ở nhà (home)</option>
                  <option value="away">Vắng nhà (away)</option>
                  <option value="night">Ngủ đêm (night)</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-300">Giờ kích hoạt</label>
                <input
                  type="time"
                  value={triggerTime}
                  onChange={(e) => setTriggerTime(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-300">Ngày trong tuần</label>
              <div className="flex flex-wrap gap-1.5">
                {DAYS.map((d) => (
                  <button
                    key={d.id}
                    type="button"
                    onClick={() => toggleDay(d.id)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                      days.includes(d.id)
                        ? 'bg-indigo-600 text-white'
                        : 'bg-slate-800 text-slate-400'
                    }`}
                  >
                    {d.label}
                  </button>
                ))}
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-indigo-500"
            >
              <Plus className="h-4 w-4" />
              <span>Thêm lịch</span>
            </button>
          </form>
        </div>

        <div className="lg:col-span-8 space-y-3">
          {schedules.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 p-8 text-center text-sm text-slate-400">
              Chưa có lịch hẹn tự động nào (vd: 23:00 → Ngủ đêm, 06:00 → Ở nhà).
            </div>
          ) : (
            schedules.map((s) => (
              <div
                key={s.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-800 bg-slate-900/70 p-4"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-lg font-bold text-indigo-300">
                      {s.trigger_time}
                    </span>
                    <span className="text-sm font-semibold text-white">{s.name}</span>
                    <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-xs uppercase text-slate-200">
                      → {s.target_mode}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-400">
                    Các ngày:{' '}
                    {s.days_of_week
                      .map((d) => DAYS.find((x) => x.id === d)?.label)
                      .join(', ')}
                    {s.last_triggered_date
                      ? ` • Chạy gần nhất: ${s.last_triggered_date}`
                      : ''}
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={async () => {
                      await api.updateSchedule(s.id, { is_enabled: !s.is_enabled });
                      await loadSchedules();
                    }}
                    className={`rounded-lg border px-2.5 py-1.5 text-xs ${
                      s.is_enabled
                        ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                        : 'border-slate-700 bg-slate-800 text-slate-400'
                    }`}
                  >
                    <Power className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      await api.deleteSchedule(s.id);
                      await loadSchedules();
                    }}
                    className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-1.5 text-rose-300 hover:bg-rose-500/20"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
