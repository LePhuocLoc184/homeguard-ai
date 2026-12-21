import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  UserPlus,
  Trash2,
  Upload,
  Camera,
  X,
  Edit3,
  Sliders,
} from 'lucide-react';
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

const EMPTY_FACE = {
  name: '',
  trust_level: 'GREEN',
  always_allowed: true,
  allowed_days: [0, 1, 2, 3, 4, 5, 6],
  allowed_start: '07:00',
  allowed_end: '21:00',
  notify_on_green: false,
};

export default function FaceManager({ status, onStatusRefresh }) {
  const [faces, setFaces] = useState([]);
  const [form, setForm] = useState(EMPTY_FACE);
  const [editingId, setEditingId] = useState(null);
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const [threshold, setThreshold] = useState(
    status?.face_match_threshold ?? 0.363
  );
  const [enrollFaceId, setEnrollFaceId] = useState(null);
  const [webcamOn, setWebcamOn] = useState(false);

  const videoRef = useRef(null);
  const streamRef = useRef(null);

  const loadFaces = useCallback(async () => {
    try {
      const data = await api.listFaces();
      setFaces(data);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    loadFaces();
  }, [loadFaces]);

  useEffect(() => {
    if (status?.face_match_threshold !== undefined) {
      setThreshold(status.face_match_threshold);
    }
  }, [status?.face_match_threshold]);

  const stopWebcam = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setWebcamOn(false);
  }, []);

  useEffect(() => {
    return () => stopWebcam();
  }, [stopWebcam]);

  const startWebcamFor = async (faceId) => {
    setError('');
    setInfo('');
    setEnrollFaceId(faceId);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true });
      streamRef.current = stream;
      setWebcamOn(true);
      setTimeout(() => {
        if (videoRef.current) videoRef.current.srcObject = stream;
      }, 50);
    } catch (err) {
      setError(`Không thể mở webcam: ${err.message}`);
    }
  };

  const captureAndUpload = async () => {
    const video = videoRef.current;
    if (!video || !enrollFaceId || video.videoWidth === 0) return;
    setError('');
    setInfo('');
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0);

    canvas.toBlob(
      async (blob) => {
        if (!blob) return;
        const file = new File([blob], `webcam_${Date.now()}.jpg`, {
          type: 'image/jpeg',
        });
        try {
          await api.uploadFaceSamples(enrollFaceId, [file]);
          setInfo('Đã thêm mẫu khuôn mặt từ webcam thành công!');
          await loadFaces();
        } catch (err) {
          setError(err.message);
        }
      },
      'image/jpeg',
      0.92
    );
  };

  const handleFileUpload = async (faceId, fileList) => {
    const files = Array.from(fileList || []);
    if (files.length === 0) return;
    setError('');
    setInfo('');
    try {
      await api.uploadFaceSamples(faceId, files);
      setInfo(`Đã thêm ${files.length} ảnh mẫu thành công!`);
      await loadFaces();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setInfo('');
    setSubmitting(true);
    try {
      if (editingId) {
        await api.updateFace(editingId, form);
      } else {
        await api.createFace(form);
      }
      setForm(EMPTY_FACE);
      setEditingId(null);
      await loadFaces();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const toggleDay = (dayId) => {
    setForm((prev) => {
      const exists = prev.allowed_days.includes(dayId);
      const next = exists
        ? prev.allowed_days.filter((d) => d !== dayId)
        : [...prev.allowed_days, dayId].sort();
      return { ...prev, allowed_days: next };
    });
  };

  const handleSaveThreshold = async () => {
    try {
      await api.updateSettings({ face_match_threshold: Number(threshold) });
      setInfo(`Đã lưu ngưỡng nhận diện khuôn mặt: ${threshold}`);
      if (onStatusRefresh) await onStatusRefresh();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-6">
      {!status?.face_models_ready && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          Chưa tìm thấy 2 file model YuNet & SFace trong <code>backend/models/</code>. Hãy chạy{' '}
          <code>python backend/scripts/download_face_models.py</code> rồi khởi động lại backend để bật nhận diện khuôn mặt.
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex items-center gap-2 text-sm text-slate-200">
          <Sliders className="h-4 w-4 text-indigo-400" />
          <span>Ngưỡng SFace Cosine Similarity (mặc định 0.363):</span>
          <input
            type="number"
            step="0.01"
            min="0.1"
            max="0.95"
            value={threshold}
            onChange={(e) => setThreshold(e.target.value)}
            className="w-24 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-sm text-white"
          />
          <button
            type="button"
            onClick={handleSaveThreshold}
            className="rounded-lg bg-indigo-600 px-3 py-1 text-xs font-semibold text-white hover:bg-indigo-500"
          >
            Lưu ngưỡng
          </button>
        </div>
        <span className="text-xs text-slate-400">
          Cao hơn = chặt chẽ hơn (ít nhận nhầm); Thấp hơn = dễ khớp hơn.
        </span>
      </div>

      {webcamOn && (
        <div className="rounded-2xl border border-indigo-500/40 bg-slate-900 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white">
              Chụp ảnh mẫu khuôn mặt từ Webcam (thẳng / nghiêng trái / nghiêng phải)
            </h3>
            <button
              type="button"
              onClick={stopWebcam}
              className="rounded-lg bg-slate-800 px-3 py-1 text-xs text-slate-200 hover:bg-slate-700"
            >
              Tắt Webcam
            </button>
          </div>
          <video
            ref={videoRef}
            autoPlay
            playsInline
            muted
            className="max-h-72 w-full rounded-xl bg-black object-contain"
          />
          <div className="flex justify-center">
            <button
              type="button"
              onClick={captureAndUpload}
              className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-5 py-2 text-sm font-semibold text-white hover:bg-emerald-500"
            >
              <Camera className="h-4 w-4" />
              <span>Chụp & Lưu mẫu khuôn mặt</span>
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
          {error}
        </div>
      )}
      {info && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-300">
          {info}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="lg:col-span-4">
          <form
            onSubmit={handleSubmit}
            className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3.5"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-white">
                {editingId ? 'Sửa hồ sơ khuôn mặt' : 'Thêm thành viên / khách'}
              </h2>
              {editingId && (
                <button
                  type="button"
                  onClick={() => {
                    setEditingId(null);
                    setForm(EMPTY_FACE);
                  }}
                  className="rounded-lg p-1 text-slate-400 hover:bg-slate-800"
                >
                  <X className="h-4 w-4" />
                </button>
              )}
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Họ tên *
              </label>
              <input
                type="text"
                required
                placeholder="VD: Minh (Chủ nhà)"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Nhãn tin cậy
              </label>
              <select
                value={form.trust_level}
                onChange={(e) => setForm({ ...form, trust_level: e.target.value })}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              >
                <option value="GREEN">GREEN — Người nhà (tắt báo động)</option>
                <option value="YELLOW">YELLOW — Khách quen / Shipper (báo nhẹ)</option>
              </select>
            </div>

            {form.trust_level === 'GREEN' && (
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={form.notify_on_green}
                  onChange={(e) =>
                    setForm({ ...form, notify_on_green: e.target.checked })
                  }
                />
                <span>Vẫn gửi thông báo Telegram khi người này về nhà</span>
              </label>
            )}

            <label className="flex items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={form.always_allowed}
                onChange={(e) =>
                  setForm({ ...form, always_allowed: e.target.checked })
                }
              />
              <span>Luôn cho phép 24/7 (tắt để giới hạn khung giờ)</span>
            </label>

            {!form.always_allowed && (
              <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-950/60 p-3">
                <div className="flex flex-wrap gap-1.5">
                  {DAYS.map((d) => {
                    const active = form.allowed_days.includes(d.id);
                    return (
                      <button
                        key={d.id}
                        type="button"
                        onClick={() => toggleDay(d.id)}
                        className={`rounded-md px-2 py-1 text-xs font-medium ${
                          active
                            ? 'bg-indigo-600 text-white'
                            : 'bg-slate-800 text-slate-400'
                        }`}
                      >
                        {d.label}
                      </button>
                    );
                  })}
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">
                      Từ giờ
                    </label>
                    <input
                      type="time"
                      value={form.allowed_start}
                      onChange={(e) =>
                        setForm({ ...form, allowed_start: e.target.value })
                      }
                      className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-white"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-slate-400">
                      Đến giờ
                    </label>
                    <input
                      type="time"
                      value={form.allowed_end}
                      onChange={(e) =>
                        setForm({ ...form, allowed_end: e.target.value })
                      }
                      className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-white"
                    />
                  </div>
                </div>
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              <UserPlus className="h-4 w-4" />
              <span>{editingId ? 'Lưu cập nhật' : 'Tạo hồ sơ'}</span>
            </button>
          </form>
        </div>

        <div className="lg:col-span-8 space-y-4">
          {faces.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 p-8 text-center text-sm text-slate-400">
              Chưa có khuôn mặt nào trong danh bạ. Tạo hồ sơ bên trái rồi thêm ảnh mẫu từ file hoặc webcam.
            </div>
          ) : (
            faces.map((face) => (
              <div
                key={face.id}
                className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="text-base font-semibold text-white">
                        {face.name}
                      </h3>
                      <span
                        className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                          face.trust_level === 'GREEN'
                            ? 'bg-emerald-500/15 text-emerald-300'
                            : 'bg-amber-500/15 text-amber-300'
                        }`}
                      >
                        {face.trust_level}
                      </span>
                      <span className="rounded-full bg-slate-800 px-2 py-0.5 text-xs text-slate-300">
                        {face.sample_count} mẫu ảnh
                      </span>
                    </div>
                    <p className="mt-0.5 text-xs text-slate-400">
                      {face.always_allowed
                        ? 'Luôn cho phép 24/7'
                        : `Khung giờ: ${face.allowed_start} – ${face.allowed_end} (${face.allowed_days
                            .map((d) => DAYS.find((x) => x.id === d)?.label)
                            .join(', ')})`}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-700">
                      <Upload className="h-3.5 w-3.5" />
                      <span>Tải ảnh</span>
                      <input
                        type="file"
                        multiple
                        accept="image/*"
                        className="hidden"
                        onChange={(e) => handleFileUpload(face.id, e.target.files)}
                      />
                    </label>
                    <button
                      type="button"
                      onClick={() => startWebcamFor(face.id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-2.5 py-1.5 text-xs text-indigo-300 hover:bg-indigo-500/25"
                    >
                      <Camera className="h-3.5 w-3.5" />
                      <span>Chụp Webcam</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setEditingId(face.id);
                        setForm({
                          name: face.name,
                          trust_level: face.trust_level,
                          always_allowed: face.always_allowed,
                          allowed_days: face.allowed_days,
                          allowed_start: face.allowed_start,
                          allowed_end: face.allowed_end,
                          notify_on_green: face.notify_on_green,
                        });
                      }}
                      className="rounded-lg border border-slate-700 bg-slate-800 p-1.5 text-slate-200 hover:bg-slate-700"
                    >
                      <Edit3 className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        if (!window.confirm(`Xóa "${face.name}" khỏi danh bạ?`)) return;
                        await api.deleteFace(face.id);
                        await loadFaces();
                      }}
                      className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-1.5 text-rose-300 hover:bg-rose-500/20"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                {face.samples?.length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {face.samples.map((s) => (
                      <div key={s.id} className="group relative h-16 w-16 overflow-hidden rounded-lg border border-slate-700 bg-slate-950">
                        {s.sample_image_url && (
                          <img
                            src={s.sample_image_url}
                            alt={face.name}
                            className="h-full w-full object-cover"
                          />
                        )}
                        <button
                          type="button"
                          onClick={async () => {
                            await api.deleteFaceSample(face.id, s.id);
                            await loadFaces();
                          }}
                          className="absolute right-0.5 top-0.5 hidden rounded bg-black/75 px-1 text-[10px] text-rose-300 group-hover:block"
                          title="Xóa ảnh mẫu"
                        >
                          ×
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
