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
import ConfirmDialog from './ui/ConfirmDialog';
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

const EMPTY_FACE = {
  name: '',
  trust_level: 'GREEN',
  always_allowed: true,
  allowed_days: [0, 1, 2, 3, 4, 5, 6],
  allowed_start: '07:00',
  allowed_end: '21:00',
  notify_on_green: false,
};

export default function FaceManager({ status, onStatusRefresh, isAdmin = true, onToast }) {
  const [faces, setFaces] = useState([]);
  const [form, setForm] = useState(EMPTY_FACE);
  const [editingId, setEditingId] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const [threshold, setThreshold] = useState(status?.face_match_threshold ?? 0.363);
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

  useEffect(() => () => stopWebcam(), [stopWebcam]);

  const startWebcamFor = async (faceId) => {
    setError('');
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
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0);

    canvas.toBlob(
      async (blob) => {
        if (!blob) return;
        const file = new File([blob], `webcam_${Date.now()}.jpg`, { type: 'image/jpeg' });
        try {
          await api.uploadFaceSamples(enrollFaceId, [file]);
          if (onToast) onToast('success', 'Đã thêm mẫu khuôn mặt từ webcam!');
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
    try {
      await api.uploadFaceSamples(faceId, files);
      if (onToast) onToast('success', `Đã thêm ${files.length} ảnh mẫu!`);
      await loadFaces();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      if (editingId) await api.updateFace(editingId, form);
      else await api.createFace(form);
      setForm(EMPTY_FACE);
      setEditingId(null);
      if (onToast) onToast('success', 'Đã lưu hồ sơ khuôn mặt.');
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

  return (
    <div className="space-y-6">
      {!status?.face_models_ready && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          Chưa tìm thấy 2 file model YuNet & SFace trong <code>backend/models/</code>. Hãy chạy{' '}
          <code>python backend/scripts/download_face_models.py</code>.
        </div>
      )}

      {isAdmin && (
        <Card className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-2 text-xs text-ink">
            <Sliders className="h-4 w-4 text-indigo-400" />
            <span>Ngưỡng SFace Cosine Similarity:</span>
            <input
              type="number"
              step="0.01"
              min="0.1"
              max="0.95"
              value={threshold}
              onChange={(e) => setThreshold(e.target.value)}
              className="w-24 rounded-lg border border-line bg-elevated px-2.5 py-1 text-xs text-ink"
            />
            <Button
              size="xs"
              onClick={async () => {
                await api.updateSettings({ face_match_threshold: Number(threshold) });
                if (onToast) onToast('success', `Đã lưu ngưỡng: ${threshold}`);
                if (onStatusRefresh) await onStatusRefresh();
              }}
            >
              Lưu ngưỡng
            </Button>
          </div>
          <span className="text-xs text-muted">
            Cao hơn = chặt chẽ hơn; Thấp hơn = dễ khớp hơn (mặc định 0.363).
          </span>
        </Card>
      )}

      {webcamOn && (
        <Card className="border-indigo-500/40 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-ink">
              Chụp ảnh mẫu khuôn mặt từ Webcam
            </h3>
            <Button size="xs" variant="secondary" onClick={stopWebcam}>
              Tắt Webcam
            </Button>
          </div>
          <video
            ref={videoRef}
            autoPlay
            playsInline
            muted
            className="max-h-72 w-full rounded-xl bg-black object-contain"
          />
          <div className="flex justify-center">
            <Button variant="success" onClick={captureAndUpload}>
              <Camera className="h-4 w-4" />
              <span>Chụp & Lưu mẫu</span>
            </Button>
          </div>
        </Card>
      )}

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {isAdmin && (
          <div className="lg:col-span-4">
            <Card>
              <form onSubmit={handleSubmit} className="space-y-3.5">
                <div className="flex items-center justify-between">
                  <h2 className="text-base font-semibold text-ink">
                    {editingId ? 'Sửa hồ sơ' : 'Thêm thành viên / khách'}
                  </h2>
                  {editingId && (
                    <button
                      type="button"
                      onClick={() => {
                        setEditingId(null);
                        setForm(EMPTY_FACE);
                      }}
                      className="rounded-lg p-1 text-muted hover:text-ink"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  )}
                </div>

                <div>
                  <label className="mb-1 block text-xs font-medium text-muted">Họ tên *</label>
                  <input
                    type="text"
                    required
                    placeholder="VD: Minh (Chủ nhà)"
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                  />
                </div>

                <div>
                  <label className="mb-1 block text-xs font-medium text-muted">Nhãn tin cậy</label>
                  <select
                    value={form.trust_level}
                    onChange={(e) => setForm({ ...form, trust_level: e.target.value })}
                    className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                  >
                    <option value="GREEN">GREEN — Người nhà</option>
                    <option value="YELLOW">YELLOW — Khách quen / Shipper</option>
                  </select>
                </div>

                {form.trust_level === 'GREEN' && (
                  <label className="flex items-center gap-2 text-xs text-ink">
                    <input
                      type="checkbox"
                      checked={form.notify_on_green}
                      onChange={(e) => setForm({ ...form, notify_on_green: e.target.checked })}
                    />
                    <span>Vẫn báo Telegram khi người này về nhà</span>
                  </label>
                )}

                <label className="flex items-center gap-2 text-xs text-ink">
                  <input
                    type="checkbox"
                    checked={form.always_allowed}
                    onChange={(e) => setForm({ ...form, always_allowed: e.target.checked })}
                  />
                  <span>Luôn cho phép 24/7</span>
                </label>

                {!form.always_allowed && (
                  <div className="space-y-3 rounded-xl border border-line bg-elevated/60 p-3">
                    <div className="flex flex-wrap gap-1.5">
                      {DAYS.map((d) => (
                        <button
                          key={d.id}
                          type="button"
                          onClick={() => toggleDay(d.id)}
                          className={`rounded-md px-2 py-1 text-xs font-medium ${
                            form.allowed_days.includes(d.id)
                              ? 'bg-indigo-600 text-white'
                              : 'bg-slate-800/40 text-muted'
                          }`}
                        >
                          {d.label}
                        </button>
                      ))}
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <input
                        type="time"
                        value={form.allowed_start}
                        onChange={(e) => setForm({ ...form, allowed_start: e.target.value })}
                        className="rounded-lg border border-line bg-elevated px-2 py-1.5 text-xs text-ink"
                      />
                      <input
                        type="time"
                        value={form.allowed_end}
                        onChange={(e) => setForm({ ...form, allowed_end: e.target.value })}
                        className="rounded-lg border border-line bg-elevated px-2 py-1.5 text-xs text-ink"
                      />
                    </div>
                  </div>
                )}

                <Button type="submit" disabled={submitting} className="w-full">
                  <UserPlus className="h-4 w-4" />
                  <span>{editingId ? 'Lưu cập nhật' : 'Tạo hồ sơ'}</span>
                </Button>
              </form>
            </Card>
          </div>
        )}

        <div className={`${isAdmin ? 'lg:col-span-8' : 'lg:col-span-12'} space-y-4`}>
          {faces.map((face) => (
            <Card key={face.id} className="space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="text-base font-semibold text-ink">{face.name}</h3>
                    <Badge tone={face.trust_level === 'GREEN' ? 'green' : 'yellow'}>
                      {face.trust_level}
                    </Badge>
                    <Badge>{face.sample_count} mẫu ảnh</Badge>
                  </div>
                  <p className="mt-0.5 text-xs text-muted">
                    {face.always_allowed
                      ? 'Luôn cho phép 24/7'
                      : `Khung giờ: ${face.allowed_start} – ${face.allowed_end} (${face.allowed_days
                          .map((d) => DAYS.find((x) => x.id === d)?.label)
                          .join(', ')})`}
                  </p>
                </div>

                {isAdmin && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-line bg-elevated px-2.5 py-1 text-xs font-medium text-ink hover:bg-slate-800/20">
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
                    <Button size="xs" variant="secondary" onClick={() => startWebcamFor(face.id)}>
                      <Camera className="h-3.5 w-3.5 text-indigo-400" />
                      <span>Chụp Webcam</span>
                    </Button>
                    <Button
                      size="xs"
                      variant="secondary"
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
                    >
                      <Edit3 className="h-3.5 w-3.5" />
                    </Button>
                    <Button size="xs" variant="danger" onClick={() => setDeleteTarget(face)}>
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                )}
              </div>

              {face.samples?.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {face.samples.map((s) => (
                    <div
                      key={s.id}
                      className="group relative h-16 w-16 overflow-hidden rounded-lg border border-line bg-slate-950"
                    >
                      {s.sample_image_url && (
                        <img src={s.sample_image_url} alt={face.name} className="h-full w-full object-cover" />
                      )}
                      {isAdmin && (
                        <button
                          type="button"
                          onClick={async () => {
                            await api.deleteFaceSample(face.id, s.id);
                            await loadFaces();
                          }}
                          className="absolute right-0.5 top-0.5 hidden rounded bg-black/75 px-1 text-[10px] text-rose-300 group-hover:block"
                        >
                          ×
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </Card>
          ))}
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Xóa hồ sơ khuôn mặt?"
        message={`Xóa "${deleteTarget?.name}" và toàn bộ ảnh mẫu khỏi danh bạ?`}
        confirmLabel="Xóa hồ sơ"
        danger
        onConfirm={async () => {
          await api.deleteFace(deleteTarget.id);
          setDeleteTarget(null);
          await loadFaces();
        }}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
