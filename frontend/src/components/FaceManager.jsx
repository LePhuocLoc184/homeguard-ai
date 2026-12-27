import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  UserPlus,
  Trash2,
  Upload,
  Camera,
  X,
  Edit3,
  Sliders,
  GitCompare,
} from 'lucide-react';
import { api } from '../api/client';
import ConfirmDialog from './ui/ConfirmDialog';
import Card from './ui/Card';
import Button from './ui/Button';
import Badge from './ui/Badge';
import Switch from './ui/Switch';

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

function describeThreshold(val) {
  if (val < 0.33) return 'Nhạy (dễ khớp khi thiếu sáng, nhưng cần nhiều mẫu)';
  if (val <= 0.41) return 'Cân bằng (khuyên dùng chuẩn SFace)';
  return 'Chặt chẽ (chống nhận nhầm tối đa, yêu cầu mặt rõ)';
}

export default function FaceManager({ status, onStatusRefresh, isAdmin = true, onToast }) {
  const [faces, setFaces] = useState([]);
  const [form, setForm] = useState(EMPTY_FACE);
  const [editingId, setEditingId] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  // Visual Threshold Lab state
  const [threshold, setThreshold] = useState(status?.face_match_threshold ?? 0.363);
  const [margin, setMargin] = useState(status?.face_ambiguity_margin ?? 0.05);
  const [antiSpoof, setAntiSpoof] = useState(status?.anti_spoof_enabled ?? true);
  const [compareFileA, setCompareFileA] = useState(null);
  const [compareFileB, setCompareFileB] = useState(null);
  const [compareRes, setCompareRes] = useState(null);
  const [comparing, setComparing] = useState(false);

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
    if (status) {
      setThreshold(status.face_match_threshold ?? 0.363);
      setMargin(status.face_ambiguity_margin ?? 0.05);
      setAntiSpoof(status.anti_spoof_enabled ?? true);
    }
  }, [status]);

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
          if (onToast) onToast('success', 'Đã thêm mẫu khuôn mặt kèm điểm chất lượng!');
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
      if (onToast) onToast('success', `Đã chấm điểm & lưu ${files.length} ảnh mẫu!`);
      await loadFaces();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleRunCompare = async () => {
    if (!compareFileA || !compareFileB) return;
    setComparing(true);
    setError('');
    try {
      const res = await api.compareTwoFaces(compareFileA, compareFileB, Number(threshold));
      setCompareRes(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setComparing(false);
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
        <div className="rounded-xl border border-[#FACC15]/60 bg-[#FEFCE8] px-4 py-3 text-xs text-[#854D0E] dark:bg-[#FACC15]/10 dark:text-[#FDE047]">
          Chưa có model YuNet & SFace trong <code>backend/models/</code>. Chạy{' '}
          <code>python backend/scripts/download_face_models.py</code> để kích hoạt.
        </div>
      )}

      {/* Visual Threshold Lab & 2-Face Comparator */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Card className="lg:col-span-7 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Sliders className="h-4 w-4 text-muted" />
              <h2 className="text-sm font-semibold text-ink">Visual Threshold Lab (Độ nhạy Face ID)</h2>
            </div>
            {isAdmin && (
              <Button
                size="xs"
                onClick={async () => {
                  await api.updateSettings({
                    face_match_threshold: Number(threshold),
                    face_ambiguity_margin: Number(margin),
                    anti_spoof_enabled: antiSpoof,
                  });
                  if (onToast) onToast('success', 'Đã cập nhật cấu hình Face Engine!');
                  if (onStatusRefresh) await onStatusRefresh();
                }}
              >
                Lưu cấu hình
              </Button>
            )}
          </div>

          <div className="space-y-2">
            <div className="flex justify-between text-xs">
              <span className="text-muted">Ngưỡng khớp khuôn mặt (Cosine):</span>
              <span className="font-semibold text-ink tabular-nums">
                {Number(threshold).toFixed(3)} — {describeThreshold(Number(threshold))}
              </span>
            </div>
            <div className="flex items-center gap-2 text-[11px] text-muted">
              <span>Nhạy (0.25)</span>
              <input
                type="range"
                min="0.25"
                max="0.55"
                step="0.005"
                disabled={!isAdmin}
                value={threshold}
                onChange={(e) => setThreshold(Number(e.target.value))}
                className="flex-1 accent-ink"
              />
              <span>Chặt (0.55)</span>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 items-center pt-1">
            <div>
              <div className="flex justify-between text-xs">
                <span className="text-muted">Khoảng cách chống nhầm (Margin):</span>
                <span className="font-semibold text-ink tabular-nums">{Number(margin).toFixed(2)}</span>
              </div>
              <input
                type="range"
                min="0.00"
                max="0.15"
                step="0.01"
                disabled={!isAdmin}
                value={margin}
                onChange={(e) => setMargin(Number(e.target.value))}
                className="mt-1 w-full accent-ink"
              />
            </div>

            <Switch
              checked={antiSpoof}
              disabled={!isAdmin}
              onChange={setAntiSpoof}
              label="Anti-Spoofing Lite (heuristic chống giơ ảnh/màn hình)"
            />
          </div>
        </Card>

        {/* 2-Photo Face Comparator */}
        <Card className="lg:col-span-5 space-y-3">
          <div className="flex items-center gap-2">
            <GitCompare className="h-4 w-4 text-muted" />
            <h2 className="text-sm font-semibold text-ink">So sánh thử 2 ảnh khuôn mặt</h2>
          </div>
          <div className="grid grid-cols-2 gap-2 text-xs">
            <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-strong bg-subtle p-3 text-center hover:border-ink">
              <span className="truncate max-w-full font-medium text-ink">
                {compareFileA ? compareFileA.name : 'Chọn Ảnh A'}
              </span>
              <input
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => setCompareFileA(e.target.files?.[0] || null)}
              />
            </label>
            <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-strong bg-subtle p-3 text-center hover:border-ink">
              <span className="truncate max-w-full font-medium text-ink">
                {compareFileB ? compareFileB.name : 'Chọn Ảnh B'}
              </span>
              <input
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => setCompareFileB(e.target.files?.[0] || null)}
              />
            </label>
          </div>
          <Button
            size="sm"
            variant="secondary"
            className="w-full"
            disabled={!compareFileA || !compareFileB || comparing}
            onClick={handleRunCompare}
          >
            {comparing ? 'Đang trích xuất TTA...' : 'Đo Similarity & Chất lượng mặt'}
          </Button>

          {compareRes && (
            <div className="rounded-lg border border-line bg-elevated p-2.5 text-xs space-y-1 tabular-nums">
              <div className="flex items-center justify-between">
                <span>
                  Similarity: <strong>{compareRes.similarity}</strong> (ngưỡng {compareRes.threshold})
                </span>
                <Badge
                  tone={
                    compareRes.verdict === 'GREEN'
                      ? 'green'
                      : compareRes.verdict === 'YELLOW'
                        ? 'yellow'
                        : 'red'
                  }
                >
                  {compareRes.verdict}
                </Badge>
              </div>
              <div className="text-[11px] text-muted">
                Chất lượng Ảnh A: {compareRes.face_a.quality_score}/100{' '}
                {compareRes.face_a.warnings?.length ? `(${compareRes.face_a.warnings.join(', ')})` : ''}
              </div>
              <div className="text-[11px] text-muted">
                Chất lượng Ảnh B: {compareRes.face_b.quality_score}/100{' '}
                {compareRes.face_b.warnings?.length ? `(${compareRes.face_b.warnings.join(', ')})` : ''}
              </div>
            </div>
          )}
        </Card>
      </div>

      {webcamOn && (
        <Card className="border-strong space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-ink">
              Chụp ảnh mẫu từ Webcam (nên chụp góc thẳng, nghiêng nhẹ trái/phải)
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
              <span>Chụp & Chấm điểm chất lượng</span>
            </Button>
          </div>
        </Card>
      )}

      {error && (
        <div className="rounded-xl border border-[#E95D3A]/45 bg-[#FEF2F2] px-4 py-2.5 text-xs text-[#991B1B] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5]">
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
                    className="w-full rounded-lg border border-line bg-elevated px-3 py-2 text-sm text-ink"
                  />
                </div>

                <div>
                  <label className="mb-1 block text-xs font-medium text-muted">Nhãn tin cậy</label>
                  <select
                    value={form.trust_level}
                    onChange={(e) => setForm({ ...form, trust_level: e.target.value })}
                    className="w-full rounded-lg border border-line bg-elevated px-3 py-2 text-sm text-ink"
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
                    <span>
                      {(status?.telegram_ui_hidden ?? true)
                        ? 'Vẫn gửi thông báo khi người này về nhà'
                        : 'Vẫn báo Telegram khi người này về nhà'}
                    </span>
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
                  <div className="space-y-3 rounded-xl border border-line bg-elevated p-3">
                    <div className="flex flex-wrap gap-1.5">
                      {DAYS.map((d) => (
                        <button
                          key={d.id}
                          type="button"
                          onClick={() => toggleDay(d.id)}
                          className={`rounded-md px-2 py-1 text-xs font-medium ${
                            form.allowed_days.includes(d.id)
                              ? 'bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)]'
                              : 'border border-line bg-subtle text-muted'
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
                        className="rounded-lg border border-line bg-canvas px-2 py-1.5 text-xs text-ink tabular-nums"
                      />
                      <input
                        type="time"
                        value={form.allowed_end}
                        onChange={(e) => setForm({ ...form, allowed_end: e.target.value })}
                        className="rounded-lg border border-line bg-canvas px-2 py-1.5 text-xs text-ink tabular-nums"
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
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-base font-semibold text-ink">{face.name}</h3>
                    <Badge tone={face.trust_level === 'GREEN' ? 'green' : 'yellow'}>
                      {face.trust_level}
                    </Badge>
                    <Badge className="tabular-nums">{face.sample_count} mẫu</Badge>
                    {face.missing_low_light_sample && (
                      <Badge tone="yellow" title="Nên chụp/thêm ít nhất 1 ảnh ở môi trường đèn tối để nhận diện ban đêm tốt hơn">
                        ⚠️ Thiếu mẫu thiếu sáng
                      </Badge>
                    )}
                  </div>
                  <p className="mt-0.5 text-xs text-muted">
                    {face.always_allowed
                      ? 'Luôn cho phép 24/7'
                      : `Khung giờ: ${face.allowed_start} – ${face.allowed_end}`}
                  </p>
                </div>

                {isAdmin && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <label className="inline-flex min-h-[38px] sm:min-h-[30px] cursor-pointer items-center gap-1.5 rounded-[8px] border border-strong bg-surface px-2.5 py-1 text-xs font-medium text-ink hover:bg-subtle">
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
                      <Camera className="h-3.5 w-3.5 text-muted" />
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
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 md:grid-cols-4">
                  {face.samples.map((s) => {
                    const q = s.quality_score ?? 80;
                    const qColor =
                      q >= 70 ? 'bg-emerald-500' : q >= 45 ? 'bg-amber-400' : 'bg-rose-500';
                    return (
                      <div
                        key={s.id}
                        className="group relative overflow-hidden rounded-xl border border-line bg-elevated p-1.5 space-y-1.5"
                      >
                        <div className="relative aspect-square overflow-hidden rounded-lg bg-black">
                          {s.sample_image_url && (
                            <img
                              src={s.sample_image_url}
                              alt={face.name}
                              className="h-full w-full object-cover"
                            />
                          )}
                          {isAdmin && (
                            <button
                              type="button"
                              aria-label="Xóa ảnh mẫu"
                              onClick={async () => {
                                await api.deleteFaceSample(face.id, s.id);
                                await loadFaces();
                              }}
                              className="absolute right-1.5 top-1.5 flex h-7 w-7 items-center justify-center rounded-md bg-black/75 text-sm font-bold text-rose-300 sm:hidden sm:group-hover:flex"
                            >
                              ×
                            </button>
                          )}
                        </div>
                        <div className="space-y-1 px-0.5">
                          <div className="flex justify-between text-[10px] tabular-nums">
                            <span className="text-muted">
                              {s.lighting_condition === 'dark'
                                ? '🌙 Thiếu sáng'
                                : s.lighting_condition === 'bright'
                                  ? '☀️ Sáng mạnh'
                                  : '💡 Đủ sáng'}
                            </span>
                            <span className="font-semibold text-ink">{Math.round(q)}/100</span>
                          </div>
                          <div className="h-1 w-full overflow-hidden rounded-full bg-elevated">
                            <div className={`h-full ${qColor}`} style={{ width: `${q}%` }} />
                          </div>
                          {s.quality_warnings?.length > 0 && (
                            <div className="truncate text-[10px] text-[#854D0E] dark:text-[#FDE047]" title={s.quality_warnings.join(', ')}>
                              ⚠️ {s.quality_warnings[0]}
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })}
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
