import React, { useState } from 'react';
import {
  Plus,
  Trash2,
  Power,
  Copy,
  Check,
  Edit3,
  X,
  Server,
  Pentagon,
  BellOff,
} from 'lucide-react';
import { api } from '../api/client';
import RoiEditorModal from './RoiEditorModal';

const EMPTY_FORM = {
  name: '',
  location: '',
  id: '',
  ftp_password: '',
  confidence_threshold: 0.45,
  cooldown_seconds: 60,
  heartbeat_enabled: true,
  offline_timeout_minutes: 15,
  fall_detection_enabled: false,
};

export default function CameraManager({ cameras, onRefresh }) {
  const [form, setForm] = useState(EMPTY_FORM);
  const [editingId, setEditingId] = useState(null);
  const [roiCamera, setRoiCamera] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [copiedKey, setCopiedKey] = useState('');

  const handleCopy = async (key, value) => {
    try {
      await navigator.clipboard.writeText(String(value));
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(''), 1500);
    } catch {
      // Clipboard may be unavailable on non-HTTPS origins
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      if (editingId) {
        const payload = {
          name: form.name,
          location: form.location,
          confidence_threshold: Number(form.confidence_threshold),
          cooldown_seconds: Number(form.cooldown_seconds),
          heartbeat_enabled: Boolean(form.heartbeat_enabled),
          offline_timeout_minutes: Number(form.offline_timeout_minutes),
          fall_detection_enabled: Boolean(form.fall_detection_enabled),
        };
        if (form.ftp_password.trim()) {
          payload.ftp_password = form.ftp_password.trim();
        }
        await api.updateCamera(editingId, payload);
      } else {
        const payload = {
          name: form.name,
          location: form.location,
          confidence_threshold: Number(form.confidence_threshold),
          cooldown_seconds: Number(form.cooldown_seconds),
          heartbeat_enabled: Boolean(form.heartbeat_enabled),
          offline_timeout_minutes: Number(form.offline_timeout_minutes),
          fall_detection_enabled: Boolean(form.fall_detection_enabled),
        };
        if (form.id.trim()) payload.id = form.id.trim();
        if (form.ftp_password.trim()) payload.ftp_password = form.ftp_password.trim();
        await api.createCamera(payload);
      }
      setForm(EMPTY_FORM);
      setEditingId(null);
      await onRefresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const startEdit = (cam) => {
    setEditingId(cam.id);
    setForm({
      name: cam.name,
      location: cam.location || '',
      id: cam.id,
      ftp_password: '',
      confidence_threshold: cam.confidence_threshold,
      cooldown_seconds: cam.cooldown_seconds,
      heartbeat_enabled: cam.heartbeat_enabled ?? true,
      offline_timeout_minutes: cam.offline_timeout_minutes ?? 15,
      fall_detection_enabled: cam.fall_detection_enabled ?? false,
    });
    setError('');
  };

  const cancelEdit = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setError('');
  };

  const handleToggle = async (cam) => {
    try {
      await api.updateCamera(cam.id, { is_active: !cam.is_active });
      await onRefresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleClearSnooze = async (cam) => {
    try {
      await api.snoozeCamera(cam.id, 0);
      await onRefresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleDelete = async (cam) => {
    if (!window.confirm(`Xóa camera "${cam.name}" và toàn bộ sự kiện liên quan?`)) {
      return;
    }
    try {
      await api.deleteCamera(cam.id);
      await onRefresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const nowMs = Date.now();

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      <div className="lg:col-span-4">
        <form
          onSubmit={handleSubmit}
          className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3.5"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-white">
              {editingId ? 'Cập nhật Camera' : 'Thêm Camera mới'}
            </h2>
            {editingId && (
              <button
                type="button"
                onClick={cancelEdit}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">
              Tên Camera *
            </label>
            <input
              type="text"
              required
              placeholder="VD: Cổng trước"
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">
              Vị trí
            </label>
            <input
              type="text"
              placeholder="VD: Tầng 1 - Sân trước"
              value={form.location}
              onChange={(e) => setForm({ ...form, location: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          {!editingId && (
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Camera ID (tùy chọn)
              </label>
              <input
                type="text"
                placeholder="Tự sinh nếu để trống (vd: cam_cong)"
                value={form.id}
                onChange={(e) => setForm({ ...form, id: e.target.value })}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
              />
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">
              {editingId ? 'Mật khẩu FTP mới (để trống nếu giữ nguyên)' : 'Mật khẩu FTP (tự sinh nếu trống)'}
            </label>
            <input
              type="text"
              placeholder="Tối thiểu 4 ký tự"
              value={form.ftp_password}
              onChange={(e) => setForm({ ...form, ftp_password: e.target.value })}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Confidence (0.1–0.99)
              </label>
              <input
                type="number"
                step="0.05"
                min="0.1"
                max="0.99"
                value={form.confidence_threshold}
                onChange={(e) =>
                  setForm({ ...form, confidence_threshold: e.target.value })
                }
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Cooldown (giây)
              </label>
              <input
                type="number"
                min="0"
                max="86400"
                value={form.cooldown_seconds}
                onChange={(e) =>
                  setForm({ ...form, cooldown_seconds: e.target.value })
                }
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 items-center pt-1">
            <label className="flex items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={form.heartbeat_enabled}
                onChange={(e) =>
                  setForm({ ...form, heartbeat_enabled: e.target.checked })
                }
              />
              <span>Cảnh báo mất kết nối</span>
            </label>
            <div>
              <label className="mb-1 block text-xs text-slate-400">
                Timeout Offline (phút)
              </label>
              <input
                type="number"
                min="1"
                max="1440"
                value={form.offline_timeout_minutes}
                onChange={(e) =>
                  setForm({ ...form, offline_timeout_minutes: e.target.value })
                }
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-white"
              />
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-2.5 space-y-1">
            <label className="flex items-center gap-2 text-xs font-medium text-slate-200">
              <input
                type="checkbox"
                checked={form.fall_detection_enabled}
                onChange={(e) =>
                  setForm({ ...form, fall_detection_enabled: e.target.checked })
                }
              />
              <span>F10: Phát hiện nghi vấn té ngã (Vision LLM)</span>
            </label>
            <p className="text-[11px] text-slate-400">
              Lưu ý: Phân tích từ ảnh đơn có thể báo nhầm ở một số góc chụp, chỉ mang tính hỗ trợ cảnh báo sớm.
            </p>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-500 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" />
            <span>{editingId ? 'Lưu thay đổi' : 'Thêm Camera'}</span>
          </button>
        </form>
      </div>

      <div className="lg:col-span-8 space-y-4">
        {cameras.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 p-8 text-center text-sm text-slate-400">
            Chưa có camera nào. Hãy thêm camera đầu tiên ở cột bên trái để lấy thông tin FTP/HTTP.
          </div>
        ) : (
          cameras.map((cam) => {
            const conn = cam.connection_info;
            const isSnoozed =
              cam.snoozed_until && new Date(cam.snoozed_until).getTime() > nowMs;

            return (
              <div
                key={cam.id}
                className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-base font-semibold text-white">
                        {cam.name}
                      </h3>
                      <span
                        className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                          cam.is_active
                            ? 'bg-emerald-500/15 text-emerald-300'
                            : 'bg-slate-800 text-slate-400'
                        }`}
                      >
                        {cam.is_active ? 'Đang bật' : 'Đã tắt'}
                      </span>
                      {cam.heartbeat_enabled && (
                        <span
                          className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                            cam.is_offline
                              ? 'bg-rose-500/15 text-rose-300'
                              : 'bg-sky-500/15 text-sky-300'
                          }`}
                        >
                          {cam.is_offline ? 'OFFLINE' : 'ONLINE'}
                        </span>
                      )}
                      {cam.fall_detection_enabled && (
                        <span className="rounded-full bg-purple-500/15 px-2 py-0.5 text-xs font-medium text-purple-300">
                          F10 Té ngã ON
                        </span>
                      )}
                      {isSnoozed && (
                        <button
                          type="button"
                          onClick={() => handleClearSnooze(cam)}
                          className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-xs font-medium text-amber-300 hover:bg-amber-500/25"
                          title="Bấm để bật lại cảnh báo ngay"
                        >
                          <BellOff className="h-3 w-3" />
                          <span>
                            Snooze đến{' '}
                            {new Date(cam.snoozed_until).toLocaleTimeString('vi-VN', {
                              hour: '2-digit',
                              minute: '2-digit',
                            })}{' '}
                            (Bật lại)
                          </span>
                        </button>
                      )}
                    </div>
                    <p className="mt-0.5 text-xs text-slate-400">
                      ID: <code className="text-slate-300">{cam.id}</code>
                      {cam.location ? ` • ${cam.location}` : ''} • Conf:{' '}
                      {cam.confidence_threshold} • Cooldown: {cam.cooldown_seconds}s
                      {cam.heartbeat_enabled
                        ? ` • Offline sau ${cam.offline_timeout_minutes}p`
                        : ''}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setRoiCamera(cam)}
                      className="inline-flex items-center gap-1 rounded-lg border border-orange-500/30 bg-orange-500/10 px-2.5 py-1.5 text-xs font-medium text-orange-300 hover:bg-orange-500/20"
                    >
                      <Pentagon className="h-3.5 w-3.5" />
                      <span>ROI ({cam.roi_polygons?.length || 0})</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleToggle(cam)}
                      title={cam.is_active ? 'Tắt camera' : 'Bật camera'}
                      className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                        cam.is_active
                          ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20'
                          : 'border-slate-700 bg-slate-800 text-slate-300 hover:bg-slate-700'
                      }`}
                    >
                      <Power className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => startEdit(cam)}
                      title="Chỉnh sửa"
                      className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
                    >
                      <Edit3 className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDelete(cam)}
                      title="Xóa camera"
                      className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-2.5 py-1.5 text-xs text-rose-300 hover:bg-rose-500/20"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                {conn && (
                  <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3 text-xs">
                    <div className="mb-2 flex items-center gap-1.5 font-semibold text-slate-300">
                      <Server className="h-3.5 w-3.5 text-indigo-400" />
                      <span>Thông tin kết nối Camera (FTP & HTTP)</span>
                    </div>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      {[
                        ['FTP Host', `${conn.ftp_host}:${conn.ftp_port}`, `${cam.id}-host`, conn.ftp_host],
                        ['FTP User', conn.ftp_username, `${cam.id}-user`, conn.ftp_username],
                        ['FTP Pass', conn.ftp_password, `${cam.id}-pass`, conn.ftp_password],
                        ['HTTP Upload', conn.http_ingest_url, `${cam.id}-http`, conn.http_ingest_url],
                      ].map(([label, display, copyId, copyVal]) => (
                        <div
                          key={copyId}
                          className="flex items-center justify-between gap-2 rounded-lg border border-slate-800/80 bg-slate-900/60 px-2.5 py-1.5"
                        >
                          <div className="min-w-0">
                            <span className="text-slate-400">{label}: </span>
                            <code className="break-all text-slate-200">{display}</code>
                          </div>
                          <button
                            type="button"
                            onClick={() => handleCopy(copyId, copyVal)}
                            className="shrink-0 rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
                            title="Copy"
                          >
                            {copiedKey === copyId ? (
                              <Check className="h-3.5 w-3.5 text-emerald-400" />
                            ) : (
                              <Copy className="h-3.5 w-3.5" />
                            )}
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      {roiCamera && (
        <RoiEditorModal
          camera={roiCamera}
          onClose={() => setRoiCamera(null)}
          onSaved={onRefresh}
        />
      )}
    </div>
  );
}
