import React, { useState, useEffect, useCallback } from 'react';
import { RefreshCw, X, CheckCircle2 } from 'lucide-react';
import { api } from '../api/client';

const LEVEL_STYLES = {
  GREEN: 'border-emerald-500/30 bg-emerald-500/15 text-emerald-300',
  YELLOW: 'border-amber-500/30 bg-amber-500/15 text-amber-300',
  RED: 'border-rose-500/30 bg-rose-500/15 text-rose-300',
};

export default function EventTimeline({ cameras, refreshToken }) {
  const [events, setEvents] = useState([]);
  const [total, setTotal] = useState(0);
  const [cameraId, setCameraId] = useState('');
  const [alertLevel, setAlertLevel] = useState('');
  const [date, setDate] = useState('');
  const [loading, setLoading] = useState(false);
  const [selectedEvent, setSelectedEvent] = useState(null);

  const loadEvents = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.listEvents({
        cameraId: cameraId || undefined,
        alertLevel: alertLevel || undefined,
        date: date || undefined,
        limit: 48,
      });
      setEvents(data.items || []);
      setTotal(data.total || 0);
    } finally {
      setLoading(false);
    }
  }, [cameraId, alertLevel, date]);

  useEffect(() => {
    loadEvents();
  }, [loadEvents, refreshToken]);

  const handleAck = async (evId) => {
    const updated = await api.ackEvent(evId);
    setEvents((prev) => prev.map((e) => (e.id === evId ? updated : e)));
    if (selectedEvent?.id === evId) setSelectedEvent(updated);
  };

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3 rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <div>
            <label className="mb-1 block text-xs text-slate-400">Camera</label>
            <select
              value={cameraId}
              onChange={(e) => setCameraId(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
            >
              <option value="">Tất cả camera</option>
              {cameras.map((cam) => (
                <option key={cam.id} value={cam.id}>
                  {cam.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs text-slate-400">Mức độ</label>
            <select
              value={alertLevel}
              onChange={(e) => setAlertLevel(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
            >
              <option value="">Tất cả</option>
              <option value="RED">RED</option>
              <option value="YELLOW">YELLOW</option>
              <option value="GREEN">GREEN</option>
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs text-slate-400">Ngày (UTC)</label>
            <input
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
            />
          </div>
        </div>

        <div className="flex items-center gap-3">
          <span className="text-xs text-slate-400">Tổng: {total} sự kiện</span>
          <button
            type="button"
            onClick={loadEvents}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Làm mới</span>
          </button>
        </div>
      </div>

      {events.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 p-10 text-center text-sm text-slate-400">
          Chưa có sự kiện nào khớp bộ lọc.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {events.map((ev) => (
            <article
              key={ev.id}
              onClick={() => setSelectedEvent(ev)}
              className="cursor-pointer overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/70 transition hover:border-slate-700"
            >
              <div className="relative aspect-video bg-slate-950">
                <img
                  src={ev.annotated_image_url}
                  alt={`Event ${ev.id}`}
                  className="h-full w-full object-cover"
                  loading="lazy"
                />
                <span
                  className={`absolute left-2.5 top-2.5 rounded-full border px-2 py-0.5 text-[11px] font-semibold backdrop-blur ${
                    LEVEL_STYLES[ev.alert_level] || LEVEL_STYLES.GREEN
                  }`}
                >
                  {ev.fall_detected ? 'TÉ NGÃ' : ev.alert_level}
                </span>
                <span className="absolute right-2.5 top-2.5 rounded-full bg-slate-950/80 px-2 py-0.5 text-[11px] text-slate-200">
                  {ev.person_count} người
                </span>
                {ev.acknowledged && (
                  <span className="absolute bottom-2 right-2 inline-flex items-center gap-1 rounded-full bg-emerald-600/90 px-2 py-0.5 text-[10px] font-semibold text-white">
                    <CheckCircle2 className="h-3 w-3" />
                    Đã xác nhận
                  </span>
                )}
              </div>
              <div className="p-3 space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-white">
                    {ev.camera_name || ev.camera_id}
                  </span>
                  <span className="uppercase text-slate-400">{ev.source}</span>
                </div>
                <p className="text-[11px] text-slate-400">
                  {new Date(ev.created_at).toLocaleString('vi-VN')}
                </p>
                <p
                  className="line-clamp-2 text-xs text-slate-300"
                  title={ev.ai_description || ev.notes}
                >
                  {ev.ai_description || ev.notes}
                </p>
              </div>
            </article>
          ))}
        </div>
      )}

      {selectedEvent && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4"
          onClick={() => setSelectedEvent(null)}
        >
          <div
            className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-slate-700 bg-slate-900 p-4 space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-base font-semibold text-white">
                  {selectedEvent.camera_name} ({selectedEvent.alert_level})
                  {selectedEvent.fall_detected ? ' — ⚠️ NGHI VẤN TÉ NGÃ' : ''}
                </h3>
                <p className="text-xs text-slate-400">
                  {new Date(selectedEvent.created_at).toLocaleString('vi-VN')} •
                  Mode: {selectedEvent.house_mode} • Nguồn: {selectedEvent.source}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedEvent(null)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <img
              src={selectedEvent.annotated_image_url}
              alt="Event detail"
              className="w-full rounded-xl border border-slate-800 bg-slate-950 object-contain"
            />
            {selectedEvent.ai_description && (
              <div className="rounded-xl border border-purple-500/30 bg-purple-500/10 px-3 py-2 text-xs text-purple-100">
                <strong>Mô tả AI ({selectedEvent.vision_provider} / {selectedEvent.vision_model}):</strong>{' '}
                {selectedEvent.ai_description}
                {selectedEvent.fall_reason_vi ? ` • Lý do té ngã: ${selectedEvent.fall_reason_vi}` : ''}
              </div>
            )}
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-300">
              <span>
                Ghi chú: {selectedEvent.notes} • Telegram:{' '}
                {selectedEvent.telegram_sent ? 'Đã gửi' : 'Không gửi'}
              </span>
              {!selectedEvent.acknowledged ? (
                <button
                  type="button"
                  onClick={() => handleAck(selectedEvent.id)}
                  className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  <span>Xác nhận an toàn</span>
                </button>
              ) : (
                <span className="text-emerald-400">
                  Đã xác nhận an toàn ({selectedEvent.acknowledged_by})
                </span>
              )}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
