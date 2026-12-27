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
  Eye,
  EyeOff,
  RefreshCw,
  Lock,
  ShieldAlert,
  Clock,
  Sparkles,
  Package,
  Wrench,
  Activity,
  Crosshair,
  ArrowUp,
  ArrowDown,
  Plug,
  Play,
  KeyRound,
  Radio,
} from 'lucide-react';
import { api } from '../api/client';
import RoiEditorModal from './RoiEditorModal';
import ConfirmDialog from './ui/ConfirmDialog';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import SegmentedControl from './ui/SegmentedControl';
import { formatDateTimeVN, remainingMinutesFromUtc } from '../utils/datetime';

const EMPTY_FORM = {
  name: '',
  location: '',
  group_name: '',
  sort_order: 0,
  alert_override_note: '',
  id: '',
  ftp_password: '',
  confidence_threshold: 0.45,
  cooldown_seconds: 60,
  heartbeat_enabled: true,
  offline_timeout_minutes: 15,
  fall_detection_enabled: false,
  auto_enhance_low_light: true,
  package_watch_enabled: false,
  frame_diff_enabled: false,
  frame_diff_threshold: 0.8,
  min_ingest_interval_ms: 300,
  tamper_enabled: true,
  connection_mode: 'ftp',
  tracked_classes: ['person', 'car', 'motorcycle', 'backpack', 'handbag', 'suitcase'],
  camera_schedule: [],
};

const FORM_TABS = [
  { id: 'basic', label: 'Cơ bản' },
  { id: 'connect', label: 'Kết nối' },
  { id: 'ai', label: 'AI & Lọc' },
  { id: 'schedule', label: 'Lịch riêng' },
  { id: 'diag', label: 'Chẩn đoán' },
];

const CONNECTION_MODE_OPTIONS = [
  { id: 'ftp', label: 'FTP / FTPS', hint: 'Dahua, Hikvision, Reolink, KBVision' },
  { id: 'rtsp', label: 'RTSP / Wi-Fi', hint: 'EZVIZ, Tapo, Imou, Yoosee' },
  { id: 'http', label: 'HTTP Push', hint: 'ESP32-CAM, NVR, Script' },
  { id: 'webcam', label: 'Webcam / Phone', hint: 'Simulator trực tiếp' },
];

const INGEST_STATUS_META = {
  never: { label: 'Chưa nhận tín hiệu', tone: 'neutral' },
  ok: { label: 'Đang nhận ảnh OK', tone: 'green' },
  ftp_test_ok: { label: 'Test FTP thành công', tone: 'green' },
  non_image_ignored: { label: 'Bỏ qua file phụ', tone: 'yellow' },
  corrupt_image: { label: 'Ảnh hỏng / cắt ngang', tone: 'red' },
  auth_failed: { label: 'Sai mật khẩu / Token', tone: 'red' },
  too_large: { label: 'Ảnh quá dung lượng', tone: 'red' },
  rate_limited: { label: 'Gửi quá nhanh (Rate limit)', tone: 'yellow' },
};

const WEEKDAY_BTNS = [
  [0, 'T2'],
  [1, 'T3'],
  [2, 'T4'],
  [3, 'T5'],
  [4, 'T6'],
  [5, 'T7'],
  [6, 'CN'],
];

const PACKAGE_LABELS = {
  none: null,
  present: { label: '📦 Có kiện hàng', tone: 'yellow' },
  picked_up: { label: '📦 Đã nhận hàng', tone: 'green' },
  missing_alert: { label: '📦 MẤT KIỆN HÀNG', tone: 'red' },
};

const TRACKABLE_CLASSES = [
  ['person', 'Người'],
  ['car', 'Ô tô'],
  ['motorcycle', 'Xe máy'],
  ['bicycle', 'Xe đạp'],
  ['truck', 'Xe tải'],
  ['backpack', 'Balo'],
  ['handbag', 'Túi xách'],
  ['suitcase', 'Vali/hộp'],
  ['cat', 'Mèo'],
  ['dog', 'Chó'],
];

export default function CameraManager({
  cameras,
  onRefresh,
  isAdmin = true,
  onToast,
  onRequestSudo,
  onOpenSimulator,
  lastConnectionEvent = null,
}) {
  const [form, setForm] = useState(EMPTY_FORM);
  const [formTab, setFormTab] = useState('basic');
  const [groupFilter, setGroupFilter] = useState('ALL');
  const [editingId, setEditingId] = useState(null);
  const [diagnostics, setDiagnostics] = useState(null);
  const [diagLoading, setDiagLoading] = useState(false);
  const [calibrating, setCalibrating] = useState(false);
  const [roiCamera, setRoiCamera] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [revealedSecrets, setRevealedSecrets] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [copiedKey, setCopiedKey] = useState('');

  const loadDiagnostics = async (camId) => {
    if (!camId) return;
    setDiagLoading(true);
    try {
      const res = await api.getCameraDiagnostics(camId);
      setDiagnostics(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setDiagLoading(false);
    }
  };

  const handleSetReference = async (camId) => {
    setCalibrating(true);
    setError('');
    try {
      await api.setCameraReference(camId);
      if (onToast) onToast('success', 'Đã lưu ảnh chuẩn & độ nét gốc cho camera.');
      await onRefresh();
      if (editingId === camId) await loadDiagnostics(camId);
    } catch (err) {
      if (onToast) onToast('error', err.message);
      setError(err.message);
    } finally {
      setCalibrating(false);
    }
  };

  const handleCopy = async (key, value) => {
    try {
      await navigator.clipboard.writeText(String(value));
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(''), 1500);
    } catch {
      // Clipboard may be unavailable
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const payload = {
        name: form.name,
        location: form.location,
        group_name: form.group_name.trim(),
        sort_order: Number(form.sort_order) || 0,
        alert_override_note: form.alert_override_note.trim(),
        confidence_threshold: Number(form.confidence_threshold),
        cooldown_seconds: Number(form.cooldown_seconds),
        heartbeat_enabled: Boolean(form.heartbeat_enabled),
        offline_timeout_minutes: Number(form.offline_timeout_minutes),
        fall_detection_enabled: Boolean(form.fall_detection_enabled),
        auto_enhance_low_light: Boolean(form.auto_enhance_low_light),
        package_watch_enabled: Boolean(form.package_watch_enabled),
        frame_diff_enabled: Boolean(form.frame_diff_enabled),
        frame_diff_threshold: Number(form.frame_diff_threshold) || 0.8,
        min_ingest_interval_ms: Number(form.min_ingest_interval_ms) || 0,
        tamper_enabled: Boolean(form.tamper_enabled),
        connection_mode: form.connection_mode || 'ftp',
        tracked_classes: form.tracked_classes.includes('person')
          ? form.tracked_classes
          : ['person', ...form.tracked_classes],
        camera_schedule: (form.camera_schedule || []).map((r) => ({
          name: r.name || 'Khung giờ',
          start: r.start || '00:00',
          end: r.end || '23:59',
          days: Array.isArray(r.days) ? r.days : [0, 1, 2, 3, 4, 5, 6],
          enabled: r.enabled !== false,
          conf_override:
            r.conf_override === '' || r.conf_override === null || r.conf_override === undefined
              ? null
              : Number(r.conf_override),
          fall_override:
            r.fall_override === '' || r.fall_override === null || r.fall_override === undefined
              ? null
              : Boolean(r.fall_override),
          notify_level_min: r.notify_level_min || 'YELLOW',
        })),
      };
      if (!editingId && form.id.trim()) payload.id = form.id.trim();
      if (form.ftp_password.trim()) payload.ftp_password = form.ftp_password.trim();

      if (editingId) {
        await api.updateCamera(editingId, payload);
        if (onToast) onToast('success', 'Đã cập nhật cấu hình camera.');
      } else {
        await api.createCamera(payload);
        if (onToast) onToast('success', 'Đã thêm camera mới.');
      }
      setForm(EMPTY_FORM);
      setEditingId(null);
      setDiagnostics(null);
      setFormTab('basic');
      await onRefresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const startEdit = (cam, targetTab = 'basic') => {
    setEditingId(cam.id);
    setFormTab(targetTab);
    setForm({
      name: cam.name,
      location: cam.location || '',
      group_name: cam.group_name || '',
      sort_order: cam.sort_order ?? 0,
      alert_override_note: cam.alert_override_note || '',
      id: cam.id,
      ftp_password: '',
      confidence_threshold: cam.confidence_threshold,
      cooldown_seconds: cam.cooldown_seconds,
      heartbeat_enabled: cam.heartbeat_enabled ?? true,
      offline_timeout_minutes: cam.offline_timeout_minutes ?? 15,
      fall_detection_enabled: cam.fall_detection_enabled ?? false,
      auto_enhance_low_light: cam.auto_enhance_low_light ?? true,
      package_watch_enabled: cam.package_watch_enabled ?? false,
      frame_diff_enabled: cam.frame_diff_enabled ?? false,
      frame_diff_threshold: cam.frame_diff_threshold ?? 0.8,
      min_ingest_interval_ms: cam.min_ingest_interval_ms ?? 300,
      tamper_enabled: cam.tamper_enabled ?? true,
      connection_mode: cam.connection_mode || 'ftp',
      tracked_classes: cam.tracked_classes?.length ? cam.tracked_classes : EMPTY_FORM.tracked_classes,
      camera_schedule: Array.isArray(cam.camera_schedule) ? cam.camera_schedule : [],
    });
    setError('');
    if (targetTab === 'diag') {
      loadDiagnostics(cam.id);
    } else {
      setDiagnostics(null);
    }
  };

  const addScheduleRule = () => {
    setForm((f) => ({
      ...f,
      camera_schedule: [
        ...(f.camera_schedule || []),
        {
          name: `Khung ${(f.camera_schedule?.length || 0) + 1}`,
          start: '22:00',
          end: '06:00',
          days: [0, 1, 2, 3, 4, 5, 6],
          enabled: true,
          conf_override: null,
          fall_override: null,
          notify_level_min: 'YELLOW',
        },
      ],
    }));
  };

  const updateScheduleRule = (idx, patch) => {
    setForm((f) => ({
      ...f,
      camera_schedule: (f.camera_schedule || []).map((r, i) =>
        i === idx ? { ...r, ...patch } : r
      ),
    }));
  };

  const toggleRuleDay = (idx, dayNum) => {
    setForm((f) => ({
      ...f,
      camera_schedule: (f.camera_schedule || []).map((r, i) => {
        if (i !== idx) return r;
        const curr = Array.isArray(r.days) ? r.days : [];
        const next = curr.includes(dayNum)
          ? curr.filter((d) => d !== dayNum)
          : [...curr, dayNum].sort((a, b) => a - b);
        return { ...r, days: next };
      }),
    }));
  };

  const handleRotate = async (camId, friendlyFtpOnly = false) => {
    try {
      await api.rotateCameraCredentials(
        camId,
        true,
        !friendlyFtpOnly,
        true
      );
      setRevealedSecrets((p) => ({ ...p, [camId]: true }));
      if (onToast) {
        onToast(
          'success',
          friendlyFtpOnly
            ? 'Đã tạo mật khẩu FTP an toàn [A-Za-z0-9] (14 ký tự).'
            : 'Đã cấp lại mật khẩu FTP & Ingest Token mới.'
        );
      }
      await onRefresh();
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  const handleSaveConnectionMode = async (camId, mode) => {
    setForm((f) => ({ ...f, connection_mode: mode }));
    if (!camId) return;
    try {
      await api.updateCamera(camId, { connection_mode: mode });
      await onRefresh();
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    try {
      await api.deleteCamera(deleteTarget.id);
      if (onToast) onToast('success', `Đã xóa camera "${deleteTarget.name}".`);
      setDeleteTarget(null);
      await onRefresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const unlockSecrets = async (camId) => {
    if (!onRequestSudo) return;
    const ok = await onRequestSudo();
    if (ok) {
      await onRefresh();
      setRevealedSecrets((p) => ({ ...p, [camId]: true }));
    }
  };

  const toggleClass = (cls) => {
    if (cls === 'person') return; // person is always tracked
    setForm((f) => ({
      ...f,
      tracked_classes: f.tracked_classes.includes(cls)
        ? f.tracked_classes.filter((c) => c !== cls)
        : [...f.tracked_classes, cls],
    }));
  };

  const nowMs = Date.now();
  const groupNames = Array.from(
    new Set(cameras.map((c) => (c.group_name || '').trim()).filter(Boolean))
  );
  const visibleCameras =
    groupFilter === 'ALL'
      ? cameras
      : cameras.filter((c) => (c.group_name || '').trim() === groupFilter);

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      {isAdmin && (
        <div className="lg:col-span-5">
          <Card>
            <form onSubmit={handleSubmit} className="space-y-3.5">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-ink">
                  {editingId ? 'Cập nhật Camera' : 'Thêm Camera mới'}
                </h2>
                {editingId && (
                  <button
                    type="button"
                    onClick={() => {
                      setEditingId(null);
                      setForm(EMPTY_FORM);
                      setDiagnostics(null);
                      setFormTab('basic');
                    }}
                    className="rounded-lg p-1 text-muted hover:text-ink"
                  >
                    <X className="h-4 w-4" />
                  </button>
                )}
              </div>

              <SegmentedControl
                options={FORM_TABS}
                value={formTab}
                scrollable
                onChange={(nextTab) => {
                  if (nextTab === 'connect' && !editingId && cameras[0]) {
                    startEdit(cameras[0], 'connect');
                    return;
                  }
                  setFormTab(nextTab);
                  if (nextTab === 'diag' && editingId) loadDiagnostics(editingId);
                }}
              />

              {error && (
                <div className="rounded-xl border border-[#E95D3A]/45 bg-[#FEF2F2] px-3 py-2 text-xs text-[#991B1B] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5]">
                  {error}
                </div>
              )}

              {formTab === 'basic' && (
                <div className="space-y-3">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-muted">Tên Camera *</label>
                    <input
                      type="text"
                      required
                      placeholder="VD: Cổng trước"
                      value={form.name}
                      onChange={(e) => setForm({ ...form, name: e.target.value })}
                      className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                    />
                  </div>

                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-xs font-medium text-muted">Vị trí</label>
                      <input
                        type="text"
                        placeholder="VD: Tầng 1 - Sân trước"
                        value={form.location}
                        onChange={(e) => setForm({ ...form, location: e.target.value })}
                        className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-medium text-muted">Nhóm (Group)</label>
                      <input
                        type="text"
                        placeholder="VD: Ngoài trời"
                        value={form.group_name}
                        onChange={(e) => setForm({ ...form, group_name: e.target.value })}
                        className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    {!editingId ? (
                      <div>
                        <label className="mb-1 block text-xs font-medium text-muted">
                          Camera ID (tùy chọn)
                        </label>
                        <input
                          type="text"
                          placeholder="Tự sinh nếu trống"
                          value={form.id}
                          onChange={(e) => setForm({ ...form, id: e.target.value })}
                          className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                        />
                      </div>
                    ) : (
                      <div>
                        <label className="mb-1 block text-xs font-medium text-muted">Camera ID</label>
                        <input
                          type="text"
                          disabled
                          value={form.id}
                          className="w-full rounded-xl border border-line bg-subtle px-3 py-2 text-sm text-muted"
                        />
                      </div>
                    )}
                    <div>
                      <label className="mb-1 block text-xs font-medium text-muted">Thứ tự (nhỏ trước)</label>
                      <input
                        type="number"
                        value={form.sort_order}
                        onChange={(e) => setForm({ ...form, sort_order: e.target.value })}
                        className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink tabular-nums"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-medium text-muted">
                      {editingId ? 'Mật khẩu FTP mới (trống = giữ nguyên)' : 'Mật khẩu FTP (tự sinh mạnh nếu trống)'}
                    </label>
                    <input
                      type="text"
                      placeholder="Tối thiểu 4 ký tự"
                      value={form.ftp_password}
                      onChange={(e) => setForm({ ...form, ftp_password: e.target.value })}
                      className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-medium text-muted">
                      Ghi chú nhắc kèm cảnh báo (tùy chọn)
                    </label>
                    <input
                      type="text"
                      placeholder="VD: Gọi chú Bảo vệ 09xx nếu có xâm nhập"
                      value={form.alert_override_note}
                      onChange={(e) => setForm({ ...form, alert_override_note: e.target.value })}
                      className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-3 items-center pt-1">
                    <label className="flex items-center gap-2 text-xs text-ink">
                      <input
                        type="checkbox"
                        checked={form.heartbeat_enabled}
                        onChange={(e) => setForm({ ...form, heartbeat_enabled: e.target.checked })}
                      />
                      <span>Cảnh báo Offline</span>
                    </label>
                    <div>
                      <label className="mb-1 block text-[11px] text-muted">Timeout (phút)</label>
                      <input
                        type="number"
                        min="1"
                        max="1440"
                        value={form.offline_timeout_minutes}
                        onChange={(e) => setForm({ ...form, offline_timeout_minutes: e.target.value })}
                        className="w-full rounded-xl border border-line bg-elevated px-2.5 py-1.5 text-xs text-ink tabular-nums"
                      />
                    </div>
                  </div>
                </div>
              )}

              {formTab === 'connect' && (() => {
                const wizardCam = cameras.find((c) => c.id === editingId) || cameras[0] || null;
                if (!wizardCam) {
                  return (
                    <div className="rounded-xl border border-dashed border-line bg-subtle px-3 py-6 text-center text-xs text-muted">
                      Hãy tạo ít nhất 1 camera ở tab <strong>Cơ bản</strong> trước để xem hướng dẫn kết nối.
                    </div>
                  );
                }
                const wConn = wizardCam.connection_info;
                const wShow = Boolean(revealedSecrets[wizardCam.id]);
                const wMode = form.connection_mode || wizardCam.connection_mode || 'ftp';
                const browserOrigin = typeof window !== 'undefined' ? window.location.origin : 'http://localhost:8000';
                const browserHost = typeof window !== 'undefined' ? window.location.hostname : 'localhost';
                const effectiveFtpHost = wConn?.ftp_public_host_is_local ? browserHost : (wConn?.ftp_host || browserHost);
                const liveEvt =
                  lastConnectionEvent && lastConnectionEvent.camera_id === wizardCam.id
                    ? lastConnectionEvent
                    : null;
                const liveStatusKey = liveEvt?.status || wizardCam.last_ingest_status || 'never';
                const liveMeta = INGEST_STATUS_META[liveStatusKey] || INGEST_STATUS_META.never;
                const liveDetail = liveEvt?.detail || wizardCam.last_ingest_detail || '';
                const liveFile = liveEvt?.file_name || wizardCam.last_file_name || '';
                const liveTime = liveEvt?.timestamp || wizardCam.last_connection_test_at;
                const nonImgCnt = liveEvt?.ignored_non_image_count ?? wizardCam.ignored_non_image_count ?? 0;
                const corruptCnt = liveEvt?.rejected_corrupt_count ?? wizardCam.rejected_corrupt_count ?? 0;
                const badTokCnt = liveEvt?.rejected_bad_token_count ?? wizardCam.rejected_bad_token_count ?? 0;

                const tokenPreview =
                  wConn && wShow && wConn.secrets_unlocked ? wConn.ingest_token : '<INGEST_TOKEN>';
                const curlMultipart = `curl -X POST "${browserOrigin}/api/ingest/${wizardCam.id}" -H "X-Camera-Token: ${tokenPreview}" -F "file=@snapshot.jpg"`;
                const curlBinary = `curl -X POST "${browserOrigin}/api/ingest/${wizardCam.id}" -H "Authorization: Bearer ${tokenPreview}" -H "Content-Type: image/jpeg" --data-binary @snapshot.jpg`;
                const rtspCmd = `python simulator/rtsp_bridge.py --camera-id ${wizardCam.id} --server "${browserOrigin}" --rtsp-url "rtsp://USER:PASS@CAM_IP:554/stream1"`;
                const simCmd = `python simulator/send_test.py --camera-id ${wizardCam.id} --server "${browserOrigin}" --webcam`;

                return (
                  <div className="space-y-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <label className="font-medium text-muted shrink-0">Camera đang cấu hình:</label>
                      <select
                        value={wizardCam.id}
                        onChange={(e) => {
                          const target = cameras.find((c) => c.id === e.target.value);
                          if (target) startEdit(target, 'connect');
                        }}
                        className="min-w-0 flex-1 rounded-lg border border-line bg-elevated px-2.5 py-1.5 text-xs font-medium text-ink"
                      >
                        {cameras.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name} ({c.id})
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <div className="mb-1.5 font-semibold text-ink">1. Chọn loại kết nối Camera</div>
                      <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                        {CONNECTION_MODE_OPTIONS.map((opt) => {
                          const active = wMode === opt.id;
                          return (
                            <button
                              key={opt.id}
                              type="button"
                              onClick={() => handleSaveConnectionMode(wizardCam.id, opt.id)}
                              className={`rounded-xl border px-2.5 py-2 text-left transition ${
                                active
                                  ? 'border-ink bg-elevated text-ink'
                                  : 'border-line bg-subtle text-muted hover:text-ink'
                              }`}
                            >
                              <div className="font-semibold text-[11px]">{opt.label}</div>
                              <div className="text-[10px] opacity-80 truncate">{opt.hint}</div>
                            </button>
                          );
                        })}
                      </div>
                    </div>

                    {wMode === 'ftp' && wConn && (
                      <div className="space-y-2 rounded-xl border border-line bg-subtle p-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-1.5">
                          <span className="font-semibold text-ink">2. Thông số nhập vào Camera FTP</span>
                          <div className="flex flex-wrap items-center gap-1">
                            {wConn.secrets_unlocked ? (
                              <Button
                                size="xs"
                                variant="ghost"
                                type="button"
                                onClick={() =>
                                  setRevealedSecrets((p) => ({ ...p, [wizardCam.id]: !p[wizardCam.id] }))
                                }
                              >
                                {wShow ? <EyeOff className="h-3 w-3" /> : <Eye className="h-3 w-3" />}
                                <span>{wShow ? 'Ẩn' : 'Hiện'}</span>
                              </Button>
                            ) : (
                              <Button
                                size="xs"
                                variant="ghost"
                                type="button"
                                onClick={() => unlockSecrets(wizardCam.id)}
                              >
                                <Lock className="h-3 w-3" />
                                <span>Mở Sudo</span>
                              </Button>
                            )}
                            <Button
                              size="xs"
                              variant="secondary"
                              type="button"
                              onClick={() => handleRotate(wizardCam.id, true)}
                              title="Tạo mật khẩu chỉ gồm chữ và số [A-Za-z0-9] tương thích camera đời cũ"
                            >
                              <KeyRound className="h-3 w-3" />
                              <span>Tạo mật khẩu FTP an toàn</span>
                            </Button>
                          </div>
                        </div>

                        {wConn.ftp_public_host_is_local && (
                          <div className="flex items-start gap-2 rounded-lg border border-[#FACC15]/60 bg-[#FEFCE8] px-2.5 py-1.5 text-[11px] text-[#854D0E] dark:bg-[#FACC15]/10 dark:text-[#FDE047]">
                            <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                            <span>
                              <code>FTP_PUBLIC_HOST</code> đang là <strong>{wConn.ftp_host || 'localhost'}</strong>. Camera thật trong LAN/WAN cần đổi sang IP LAN máy chủ (vd <strong>{browserHost}</strong>) hoặc IP Public VPS trong <code>.env</code> để Passive Mode không bị timeout.
                            </span>
                          </div>
                        )}

                        <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                          {[
                            ['Server / Host', effectiveFtpHost, `wiz-host-${wizardCam.id}`, effectiveFtpHost],
                            ['Port (FTP)', String(wConn.ftp_port), `wiz-port-${wizardCam.id}`, String(wConn.ftp_port)],
                            ['Username', wConn.ftp_username, `wiz-user-${wizardCam.id}`, wConn.ftp_username],
                            [
                              'Password',
                              wShow && wConn.secrets_unlocked ? wConn.ftp_password : '••••••••••••',
                              `wiz-pass-${wizardCam.id}`,
                              wConn.secrets_unlocked ? wConn.ftp_password : null,
                            ],
                            ['Thư mục gốc', '/', `wiz-dir-${wizardCam.id}`, '/'],
                            ['Passive Ports', wConn.ftp_passive_ports, `wiz-pasv-${wizardCam.id}`, wConn.ftp_passive_ports],
                          ].map(([lbl, disp, cKey, cVal]) => (
                            <div
                              key={cKey}
                              className="flex items-center justify-between gap-2 rounded-lg border border-line bg-canvas px-2 py-1"
                            >
                              <div className="min-w-0">
                                <div className="text-[10px] text-muted">{lbl}</div>
                                <code className="block truncate text-[11px] text-ink tabular-nums">{disp}</code>
                              </div>
                              <button
                                type="button"
                                onClick={() =>
                                  cVal === null ? unlockSecrets(wizardCam.id) : handleCopy(cKey, cVal)
                                }
                                className="flex h-9 w-9 sm:h-7 sm:w-7 shrink-0 items-center justify-center rounded-md text-muted hover:bg-subtle hover:text-ink"
                                title="Copy"
                              >
                                {copiedKey === cKey ? (
                                  <Check className="h-3.5 w-3.5 text-emerald-500" />
                                ) : (
                                  <Copy className="h-3.5 w-3.5" />
                                )}
                              </button>
                            </div>
                          ))}
                        </div>
                        <p className="text-[11px] text-muted leading-relaxed">
                          <strong>Mẹo theo hãng:</strong> Chọn <strong>FTP (không chọn SFTP cổng 22)</strong>, bật{' '}
                          <strong>Passive Mode (PASV)</strong>. Dahua/Hikvision/Reolink đặt Remote Dir <code>/</code>, bấm nút{' '}
                          <em>Test FTP</em> ngay trên camera để kiểm tra ở ô Trạng thái bên dưới.
                        </p>
                      </div>
                    )}

                    {wMode === 'rtsp' && (
                      <div className="space-y-2 rounded-xl border border-line bg-subtle p-2.5">
                        <div className="font-semibold text-ink">2. Kết nối qua RTSP Bridge (EZVIZ / Tapo / Imou)</div>
                        <p className="text-[11px] text-muted">
                          Camera Wi-Fi không có FTP? Chạy script <code>simulator/rtsp_bridge.py</code> trên máy LAN/Raspberry Pi để chỉ đẩy frame khi có chuyển động:
                        </p>
                        <div className="flex items-start justify-between gap-2 rounded-lg border border-line bg-canvas p-2">
                          <code className="break-all text-[11px] text-ink">{rtspCmd}</code>
                          <button
                            type="button"
                            onClick={() => handleCopy(`wiz-rtsp-${wizardCam.id}`, rtspCmd)}
                            className="shrink-0 rounded p-1 text-muted hover:text-ink"
                            title="Copy lệnh"
                          >
                            {copiedKey === `wiz-rtsp-${wizardCam.id}` ? (
                              <Check className="h-3.5 w-3.5 text-emerald-500" />
                            ) : (
                              <Copy className="h-3.5 w-3.5" />
                            )}
                          </button>
                        </div>
                        <p className="text-[11px] text-muted">
                          Nhiều camera cùng lúc: copy <code>simulator/rtsp_cameras.example.json</code> →{' '}
                          <code>rtsp_cameras.json</code> hoặc chạy Docker profile <code>bridge</code>.
                        </p>
                      </div>
                    )}

                    {wMode === 'http' && wConn && (
                      <div className="space-y-2 rounded-xl border border-line bg-subtle p-2.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-ink">2. HTTP Push Endpoint (ESP32-CAM / NVR)</span>
                          {!wConn.secrets_unlocked && (
                            <Button size="xs" variant="ghost" type="button" onClick={() => unlockSecrets(wizardCam.id)}>
                              <Lock className="h-3 w-3" />
                              <span>Mở Sudo lấy Token</span>
                            </Button>
                          )}
                        </div>
                        <div className="flex items-start justify-between gap-2 rounded-lg border border-line bg-canvas p-2">
                          <code className="break-all text-[11px] text-ink">{curlMultipart}</code>
                          <button
                            type="button"
                            onClick={() => handleCopy(`wiz-curl1-${wizardCam.id}`, curlMultipart)}
                            className="shrink-0 rounded p-1 text-muted hover:text-ink"
                            title="Copy cURL multipart"
                          >
                            {copiedKey === `wiz-curl1-${wizardCam.id}` ? (
                              <Check className="h-3.5 w-3.5 text-emerald-500" />
                            ) : (
                              <Copy className="h-3.5 w-3.5" />
                            )}
                          </button>
                        </div>
                        <div className="flex items-start justify-between gap-2 rounded-lg border border-line bg-canvas p-2">
                          <code className="break-all text-[11px] text-ink">{curlBinary}</code>
                          <button
                            type="button"
                            onClick={() => handleCopy(`wiz-curl2-${wizardCam.id}`, curlBinary)}
                            className="shrink-0 rounded p-1 text-muted hover:text-ink"
                            title="Copy cURL raw binary"
                          >
                            {copiedKey === `wiz-curl2-${wizardCam.id}` ? (
                              <Check className="h-3.5 w-3.5 text-emerald-500" />
                            ) : (
                              <Copy className="h-3.5 w-3.5" />
                            )}
                          </button>
                        </div>
                      </div>
                    )}

                    {wMode === 'webcam' && (
                      <div className="space-y-2 rounded-xl border border-line bg-subtle p-2.5">
                        <div className="font-semibold text-ink">2. Giả lập Webcam Laptop / Điện thoại</div>
                        <div className="flex items-start justify-between gap-2 rounded-lg border border-line bg-canvas p-2">
                          <code className="break-all text-[11px] text-ink">{simCmd}</code>
                          <button
                            type="button"
                            onClick={() => handleCopy(`wiz-sim-${wizardCam.id}`, simCmd)}
                            className="shrink-0 rounded p-1 text-muted hover:text-ink"
                            title="Copy lệnh Simulator"
                          >
                            {copiedKey === `wiz-sim-${wizardCam.id}` ? (
                              <Check className="h-3.5 w-3.5 text-emerald-500" />
                            ) : (
                              <Copy className="h-3.5 w-3.5" />
                            )}
                          </button>
                        </div>
                      </div>
                    )}

                    {/* 3. Live SSE Connection Listener */}
                    <div className="space-y-2 rounded-xl border border-line bg-subtle p-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 font-semibold text-ink">
                          <Radio className="h-3.5 w-3.5 text-[#34D399]" />
                          <span>3. Trạng thái nhận tín hiệu trực tiếp (SSE)</span>
                        </div>
                        <Badge tone={liveMeta.tone}>{liveMeta.label}</Badge>
                      </div>
                      <div className="space-y-1 text-[11px] text-muted tabular-nums">
                        <div>
                          Cập nhật gần nhất:{' '}
                          <strong className="text-ink">
                            {liveTime ? formatDateTimeVN(liveTime) : 'Chưa có'}
                          </strong>
                        </div>
                        {liveFile && (
                          <div>
                            File mới nhất: <code className="text-ink break-all">{liveFile}</code>
                          </div>
                        )}
                        {liveDetail && (
                          <div className="text-ink">{liveDetail}</div>
                        )}
                        <div className="flex flex-wrap gap-3 pt-0.5 text-[10px]">
                          <span>Bỏ qua non-image: <strong className="text-ink">{nonImgCnt}</strong></span>
                          <span>Ảnh lỗi: <strong className="text-ink">{corruptCnt}</strong></span>
                          <span>Sai token/pass: <strong className="text-ink">{badTokCnt}</strong></span>
                        </div>
                      </div>
                      {onOpenSimulator && (
                        <Button
                          type="button"
                          size="sm"
                          variant="primary"
                          onClick={() => onOpenSimulator(wizardCam.id)}
                          className="w-full"
                        >
                          <Play className="h-3.5 w-3.5" />
                          <span>Mở Simulator test nhanh</span>
                        </Button>
                      )}
                    </div>
                  </div>
                );
              })()}

              {formTab === 'ai' && (
                <div className="space-y-3">
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="mb-1 block text-xs font-medium text-muted">Confidence</label>
                      <input
                        type="number"
                        step="0.05"
                        min="0.1"
                        max="0.99"
                        value={form.confidence_threshold}
                        onChange={(e) => setForm({ ...form, confidence_threshold: e.target.value })}
                        className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink tabular-nums"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-medium text-muted">Cooldown (s)</label>
                      <input
                        type="number"
                        min="0"
                        max="86400"
                        value={form.cooldown_seconds}
                        onChange={(e) => setForm({ ...form, cooldown_seconds: e.target.value })}
                        className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink tabular-nums"
                      />
                    </div>
                  </div>

                  <div className="rounded-xl border border-line bg-subtle p-2.5 space-y-2">
                    <label className="flex items-center gap-2 text-xs font-medium text-ink">
                      <input
                        type="checkbox"
                        checked={form.frame_diff_enabled}
                        onChange={(e) => setForm({ ...form, frame_diff_enabled: e.target.checked })}
                      />
                      <span>Bỏ qua ảnh tĩnh để tiết kiệm CPU (Frame-Diff Skip)</span>
                    </label>
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label className="mb-0.5 block text-[11px] text-muted">Ngưỡng thay đổi (%)</label>
                        <input
                          type="number"
                          step="0.1"
                          min="0.05"
                          max="50"
                          value={form.frame_diff_threshold}
                          onChange={(e) => setForm({ ...form, frame_diff_threshold: e.target.value })}
                          className="w-full rounded-lg border border-line bg-canvas px-2 py-1 text-xs text-ink tabular-nums"
                        />
                      </div>
                      <div>
                        <label className="mb-0.5 block text-[11px] text-muted">Chặn bão ảnh (ms)</label>
                        <input
                          type="number"
                          min="0"
                          max="60000"
                          step="50"
                          value={form.min_ingest_interval_ms}
                          onChange={(e) => setForm({ ...form, min_ingest_interval_ms: e.target.value })}
                          className="w-full rounded-lg border border-line bg-canvas px-2 py-1 text-xs text-ink tabular-nums"
                        />
                      </div>
                    </div>
                  </div>

                  <div className="rounded-xl border border-line bg-subtle p-2.5 space-y-2">
                    <label className="flex items-center gap-2 text-xs font-medium text-ink">
                      <input
                        type="checkbox"
                        checked={form.tamper_enabled}
                        onChange={(e) => setForm({ ...form, tamper_enabled: e.target.checked })}
                      />
                      <ShieldAlert className="h-3.5 w-3.5 text-[#D94E2D]" />
                      <span>Chống phá hoại (che ống kính / làm mờ / xoay góc)</span>
                    </label>
                    <label className="flex items-center gap-2 text-xs font-medium text-ink">
                      <input
                        type="checkbox"
                        checked={form.fall_detection_enabled}
                        onChange={(e) => setForm({ ...form, fall_detection_enabled: e.target.checked })}
                      />
                      <span>F10: Phát hiện nghi vấn té ngã</span>
                    </label>
                    <label className="flex items-center gap-2 text-xs font-medium text-ink">
                      <input
                        type="checkbox"
                        checked={form.auto_enhance_low_light}
                        onChange={(e) => setForm({ ...form, auto_enhance_low_light: e.target.checked })}
                      />
                      <Sparkles className="h-3.5 w-3.5 text-muted" />
                      <span>Tự tăng sáng ban đêm (CLAHE + Gamma)</span>
                    </label>
                    <label className="flex items-center gap-2 text-xs font-medium text-ink">
                      <input
                        type="checkbox"
                        checked={form.package_watch_enabled}
                        onChange={(e) => setForm({ ...form, package_watch_enabled: e.target.checked })}
                      />
                      <Package className="h-3.5 w-3.5 text-muted" />
                      <span>Canh kiện hàng có trạng thái (Nhận / Mất)</span>
                    </label>
                  </div>

                  <div className="space-y-1.5">
                    <div className="text-xs font-medium text-muted">Đối tượng theo dõi</div>
                    <div className="flex flex-wrap gap-1.5">
                      {TRACKABLE_CLASSES.map(([cls, label]) => {
                        const on = form.tracked_classes.includes(cls) || cls === 'person';
                        return (
                          <button
                            key={cls}
                            type="button"
                            onClick={() => toggleClass(cls)}
                            className={`rounded-full border px-2.5 py-1 text-[11px] font-medium transition ${
                              on
                                ? 'border-ink bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)]'
                                : 'border-line bg-subtle text-muted hover:text-ink'
                            } ${cls === 'person' ? 'cursor-default' : ''}`}
                          >
                            {label}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              )}

              {formTab === 'schedule' && (
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-muted">
                      Ghi đè Confidence / F10 / mức báo theo khung giờ VN (+07:00)
                    </span>
                    <Button type="button" size="xs" variant="secondary" onClick={addScheduleRule}>
                      <Plus className="h-3.5 w-3.5" />
                      <span>Thêm khung</span>
                    </Button>
                  </div>

                  {(form.camera_schedule || []).length === 0 ? (
                    <div className="rounded-xl border border-dashed border-line bg-subtle px-3 py-5 text-center text-xs text-muted">
                      Chưa có khung giờ riêng. Camera đang dùng cấu hình mặc định 24/7.
                    </div>
                  ) : (
                    <div className="max-h-72 space-y-2.5 overflow-y-auto pr-0.5">
                      {form.camera_schedule.map((rule, idx) => (
                        <div key={idx} className="rounded-xl border border-line bg-subtle p-2.5 space-y-2 text-xs">
                          <div className="flex items-center gap-2">
                            <input
                              type="checkbox"
                              checked={rule.enabled !== false}
                              onChange={(e) => updateScheduleRule(idx, { enabled: e.target.checked })}
                            />
                            <input
                              type="text"
                              value={rule.name || ''}
                              onChange={(e) => updateScheduleRule(idx, { name: e.target.value })}
                              placeholder="Tên khung giờ"
                              className="min-w-0 flex-1 rounded-lg border border-line bg-canvas px-2 py-1 text-xs text-ink"
                            />
                            <button
                              type="button"
                              onClick={() =>
                                setForm((f) => ({
                                  ...f,
                                  camera_schedule: f.camera_schedule.filter((_, i) => i !== idx),
                                }))
                              }
                              className="rounded p-1 text-muted hover:text-[#D94E2D]"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>

                          <div className="grid grid-cols-2 gap-2">
                            <div>
                              <span className="text-[11px] text-muted">Từ giờ</span>
                              <input
                                type="time"
                                value={rule.start || '22:00'}
                                onChange={(e) => updateScheduleRule(idx, { start: e.target.value })}
                                className="mt-0.5 w-full rounded-lg border border-line bg-canvas px-2 py-1 text-xs text-ink tabular-nums"
                              />
                            </div>
                            <div>
                              <span className="text-[11px] text-muted">Đến giờ</span>
                              <input
                                type="time"
                                value={rule.end || '06:00'}
                                onChange={(e) => updateScheduleRule(idx, { end: e.target.value })}
                                className="mt-0.5 w-full rounded-lg border border-line bg-canvas px-2 py-1 text-xs text-ink tabular-nums"
                              />
                            </div>
                          </div>

                          <div className="flex flex-wrap gap-1">
                            {WEEKDAY_BTNS.map(([dNum, dLbl]) => {
                              const activeDay = (rule.days || []).includes(dNum);
                              return (
                                <button
                                  key={dNum}
                                  type="button"
                                  onClick={() => toggleRuleDay(idx, dNum)}
                                  className={`rounded-md border px-2 py-0.5 text-[11px] font-medium ${
                                    activeDay
                                      ? 'border-ink bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)]'
                                      : 'border-line bg-canvas text-muted'
                                  }`}
                                >
                                  {dLbl}
                                </button>
                              );
                            })}
                          </div>

                          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                            <div>
                              <span className="text-[10px] text-muted">Conf ghi đè</span>
                              <input
                                type="number"
                                step="0.05"
                                min="0.1"
                                max="0.99"
                                placeholder="Mặc định"
                                value={rule.conf_override ?? ''}
                                onChange={(e) =>
                                  updateScheduleRule(idx, {
                                    conf_override: e.target.value === '' ? null : e.target.value,
                                  })
                                }
                                className="mt-0.5 min-h-[38px] sm:min-h-0 w-full rounded-lg border border-line bg-canvas px-2 py-1 text-xs text-ink tabular-nums"
                              />
                            </div>
                            <div>
                              <span className="text-[10px] text-muted">F10 Té ngã</span>
                              <select
                                value={
                                  rule.fall_override === null || rule.fall_override === undefined
                                    ? ''
                                    : rule.fall_override
                                      ? 'true'
                                      : 'false'
                                }
                                onChange={(e) =>
                                  updateScheduleRule(idx, {
                                    fall_override:
                                      e.target.value === ''
                                        ? null
                                        : e.target.value === 'true',
                                  })
                                }
                                className="mt-0.5 min-h-[38px] sm:min-h-0 w-full rounded-lg border border-line bg-canvas px-1.5 py-1 text-xs text-ink"
                              >
                                <option value="">Mặc định</option>
                                <option value="true">Bật</option>
                                <option value="false">Tắt</option>
                              </select>
                            </div>
                            <div>
                              <span className="text-[10px] text-muted">Báo từ mức</span>
                              <select
                                value={rule.notify_level_min || 'YELLOW'}
                                onChange={(e) =>
                                  updateScheduleRule(idx, { notify_level_min: e.target.value })
                                }
                                className="mt-0.5 min-h-[38px] sm:min-h-0 w-full rounded-lg border border-line bg-canvas px-1.5 py-1 text-xs text-ink"
                              >
                                <option value="GREEN">GREEN</option>
                                <option value="YELLOW">YELLOW</option>
                                <option value="RED">RED</option>
                                <option value="NONE">Tắt báo</option>
                              </select>
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {formTab === 'diag' && (
                <div className="space-y-3 text-xs">
                  {!editingId ? (
                    <div className="rounded-xl border border-dashed border-line bg-subtle px-3 py-6 text-center text-muted">
                      Hãy bấm icon <strong>Sửa / Chẩn đoán</strong> trên 1 camera bên phải để xem thông số hiệu chỉnh.
                    </div>
                  ) : diagLoading ? (
                    <div className="rounded-xl border border-line bg-subtle px-3 py-6 text-center text-muted">
                      Đang tải thông số chẩn đoán...
                    </div>
                  ) : diagnostics ? (
                    <div className="space-y-2.5">
                      <div className="grid grid-cols-2 gap-2 tabular-nums">
                        <div className="rounded-xl border border-line bg-subtle p-2.5">
                          <div className="text-[11px] text-muted">Ảnh tĩnh đã bỏ qua</div>
                          <div className="text-base font-semibold text-ink">
                            {diagnostics.skipped_static_frames}
                          </div>
                        </div>
                        <div className="rounded-xl border border-line bg-subtle p-2.5">
                          <div className="text-[11px] text-muted">Chặn bão ảnh</div>
                          <div className="text-base font-semibold text-ink">
                            {diagnostics.dropped_rate_limit_count}
                          </div>
                        </div>
                        <div className="rounded-xl border border-line bg-subtle p-2.5">
                          <div className="text-[11px] text-muted">Độ nét chuẩn / Góc chuẩn</div>
                          <div className="text-sm font-semibold text-ink">
                            {diagnostics.tamper_baseline_sharpness ?? '—'}{' '}
                            {diagnostics.has_reference_frame ? '• Có mẫu' : '• Chưa đặt'}
                          </div>
                        </div>
                        <div className="rounded-xl border border-line bg-subtle p-2.5">
                          <div className="text-[11px] text-muted">AI Latency TB / 7 ngày</div>
                          <div className="text-sm font-semibold text-ink">
                            {diagnostics.avg_ai_latency_ms} ms • {diagnostics.total_events_7d} SK
                          </div>
                        </div>
                      </div>
                      <div className="rounded-xl border border-line bg-subtle px-3 py-2 text-[11px] text-muted space-y-1">
                        <div>
                          Tỉ lệ báo nhầm (7 ngày):{' '}
                          <strong className="text-ink">{diagnostics.false_positive_rate_7d}%</strong>
                        </div>
                        <div>
                          Lịch riêng đang áp dụng:{' '}
                          <strong className="text-ink">
                            {diagnostics.active_schedule_rule || 'Không (Mặc định)'}
                          </strong>
                        </div>
                        <div>
                          Lần gửi gần nhất:{' '}
                          <strong className="text-ink">
                            {diagnostics.last_seen_at
                              ? formatDateTimeVN(diagnostics.last_seen_at)
                              : 'Chưa có'}
                          </strong>
                        </div>
                      </div>
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={calibrating}
                        onClick={() => handleSetReference(editingId)}
                        className="w-full"
                      >
                        <Crosshair className="h-3.5 w-3.5" />
                        <span>
                          {calibrating
                            ? 'Đang hiệu chỉnh...'
                            : 'Đặt ảnh gần nhất làm góc chuẩn (Chống xoay/mờ)'}
                        </span>
                      </Button>
                    </div>
                  ) : null}
                </div>
              )}

              {formTab !== 'diag' && formTab !== 'connect' && (
                <Button type="submit" disabled={submitting} className="w-full">
                  <Plus className="h-4 w-4" />
                  <span>{editingId ? 'Lưu thay đổi' : 'Thêm Camera'}</span>
                </Button>
              )}
            </form>
          </Card>
        </div>
      )}

      <div className={`${isAdmin ? 'lg:col-span-7' : 'lg:col-span-12'} space-y-4`}>
        {groupNames.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            {['ALL', ...groupNames].map((grp) => {
              const active = groupFilter === grp;
              return (
                <button
                  key={grp}
                  type="button"
                  onClick={() => setGroupFilter(grp)}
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
        )}

        {visibleCameras.map((cam) => {
          const conn = cam.connection_info;
          const showSec = Boolean(revealedSecrets[cam.id]);
          const isSnoozed = remainingMinutesFromUtc(cam.snoozed_until, nowMs) > 0;
          const maintMins = remainingMinutesFromUtc(cam.maintenance_until, nowMs);
          const pkgMeta = PACKAGE_LABELS[cam.package_state || 'none'];

          return (
            <Card key={cam.id} className="space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-base font-semibold text-ink">{cam.name}</h3>
                    {cam.group_name && <Badge tone="neutral">{cam.group_name}</Badge>}
                    <Badge tone={cam.is_active ? 'green' : 'neutral'}>
                      {cam.is_active ? 'Đang bật' : 'Đã tắt'}
                    </Badge>
                    {cam.heartbeat_enabled && (
                      <Badge tone={cam.is_offline ? 'red' : 'indigo'}>
                        {cam.is_offline ? 'OFFLINE' : 'ONLINE'}
                      </Badge>
                    )}
                    {cam.fall_detection_enabled && <Badge tone="purple">F10 Té ngã</Badge>}
                    {cam.frame_diff_enabled && <Badge tone="indigo">Tiết kiệm CPU</Badge>}
                    {cam.tamper_enabled && <Badge tone="neutral">Chống phá hoại</Badge>}
                    {pkgMeta && <Badge tone={pkgMeta.tone}>{pkgMeta.label}</Badge>}
                    {maintMins > 0 && (
                      <Badge tone="yellow" className="tabular-nums">
                        Bảo trì {maintMins}p
                      </Badge>
                    )}
                    {Math.abs(cam.clock_drift_seconds || 0) > 120 && (
                      <Badge tone="red">
                        <Clock className="h-3 w-3" />
                        Lệch giờ {Math.round(cam.clock_drift_seconds)}s
                      </Badge>
                    )}
                    {isSnoozed && (
                      <button
                        type="button"
                        onClick={async () => {
                          await api.snoozeCamera(cam.id, 0);
                          await onRefresh();
                        }}
                        className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-medium text-amber-400"
                      >
                        <BellOff className="h-3 w-3" />
                        <span>Đang Snooze (Bật lại)</span>
                      </button>
                    )}
                  </div>
                  <p className="mt-0.5 text-xs text-muted tabular-nums">
                    ID: <code>{cam.id}</code>
                    {cam.location ? ` • ${cam.location}` : ''} • Thứ tự: {cam.sort_order ?? 0} • Conf:{' '}
                    {cam.confidence_threshold} • Cooldown: {cam.cooldown_seconds}s
                    {cam.skipped_static_frames > 0 ? ` • Skip tĩnh: ${cam.skipped_static_frames}` : ''}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <Button
                    size="xs"
                    variant={maintMins > 0 ? 'danger' : 'secondary'}
                    onClick={async () => {
                      await api.setCameraMaintenance(cam.id, maintMins > 0 ? 0 : 60, 'Bảo trì nhanh');
                      if (onToast) onToast('success', maintMins > 0 ? 'Đã tắt bảo trì camera.' : 'Đã bật bảo trì camera 60 phút.');
                      await onRefresh();
                    }}
                    title="Chế độ Bảo trì 1 giờ (tạm tắt thông báo)"
                  >
                    <Wrench className="h-3.5 w-3.5" />
                    <span>{maintMins > 0 ? 'Tắt bảo trì' : 'Bảo trì 1h'}</span>
                  </Button>
                  {isAdmin && (
                    <>
                      <Button
                        size="xs"
                        variant="secondary"
                        onClick={() => startEdit(cam, 'connect')}
                        title="Trình hướng dẫn Kết nối FTP / RTSP / HTTP"
                      >
                        <Plug className="h-3.5 w-3.5" />
                        <span>Kết nối</span>
                      </Button>
                      <Button
                        size="xs"
                        variant="secondary"
                        onClick={() => startEdit(cam, 'diag')}
                        title="Chẩn đoán & Đặt góc chuẩn"
                      >
                        <Activity className="h-3.5 w-3.5" />
                        <span>Chẩn đoán</span>
                      </Button>
                      <Button
                        size="xs"
                        variant="secondary"
                        onClick={async () => {
                          await api.updateCamera(cam.id, { sort_order: (cam.sort_order ?? 0) - 1 });
                          await onRefresh();
                        }}
                        title="Đẩy lên trước"
                      >
                        <ArrowUp className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        size="xs"
                        variant="secondary"
                        onClick={async () => {
                          await api.updateCamera(cam.id, { sort_order: (cam.sort_order ?? 0) + 1 });
                          await onRefresh();
                        }}
                        title="Đẩy xuống sau"
                      >
                        <ArrowDown className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        size="xs"
                        variant="secondary"
                        onClick={() => setRoiCamera(cam)}
                      >
                        <Pentagon className="h-3.5 w-3.5 text-orange-400" />
                        <span>ROI ({cam.roi_polygons?.length || 0})</span>
                      </Button>
                      <Button
                        size="xs"
                        variant={cam.is_active ? 'success' : 'secondary'}
                        onClick={async () => {
                          await api.updateCamera(cam.id, { is_active: !cam.is_active });
                          await onRefresh();
                        }}
                      >
                        <Power className="h-3.5 w-3.5" />
                      </Button>
                      <Button size="xs" variant="secondary" onClick={() => startEdit(cam, 'basic')}>
                        <Edit3 className="h-3.5 w-3.5" />
                      </Button>
                      <Button size="xs" variant="danger" onClick={() => setDeleteTarget(cam)}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </>
                  )}
                </div>
              </div>

              {conn && isAdmin && (
                <div className="rounded-xl border border-line bg-elevated/70 p-3 text-xs space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 font-semibold text-ink">
                      <Server className="h-3.5 w-3.5 text-muted" />
                      <span>Thông số kết nối Camera (FTP & HTTP)</span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      {conn.secrets_unlocked ? (
                        <Button
                          size="xs"
                          variant="ghost"
                          onClick={() =>
                            setRevealedSecrets((p) => ({ ...p, [cam.id]: !p[cam.id] }))
                          }
                        >
                          {showSec ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                          <span>{showSec ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}</span>
                        </Button>
                      ) : (
                        <Button size="xs" variant="ghost" onClick={() => unlockSecrets(cam.id)}>
                          <Lock className="h-3.5 w-3.5" />
                          <span>Mở khóa xem mật khẩu (Sudo)</span>
                        </Button>
                      )}
                      <Button size="xs" variant="secondary" onClick={() => handleRotate(cam.id)}>
                        <RefreshCw className="h-3 w-3" />
                        <span>Đổi FTP Pass & Token</span>
                      </Button>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {[
                      ['FTP Host', `${conn.ftp_host}:${conn.ftp_port}`, `${cam.id}-host`, conn.ftp_host],
                      ['FTP User', conn.ftp_username, `${cam.id}-user`, conn.ftp_username],
                      ['FTP Pass', showSec && conn.secrets_unlocked ? conn.ftp_password : '••••••••••••', `${cam.id}-pass`, conn.secrets_unlocked ? conn.ftp_password : null],
                      ['X-Camera-Token', showSec && conn.secrets_unlocked ? conn.ingest_token : '••••••••••••', `${cam.id}-tok`, conn.secrets_unlocked ? conn.ingest_token : null],
                      ['HTTP Upload', conn.http_ingest_url, `${cam.id}-http`, conn.http_ingest_url],
                    ].map(([label, display, copyId, copyVal]) => (
                      <div
                        key={copyId}
                        className="flex items-center justify-between gap-2 rounded-lg border border-line bg-canvas/50 px-2.5 py-1.5"
                      >
                        <div className="min-w-0">
                          <span className="text-muted">{label}: </span>
                          <code className="break-all text-ink">{display}</code>
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            copyVal === null ? unlockSecrets(cam.id) : handleCopy(copyId, copyVal)
                          }
                          className="flex h-9 w-9 sm:h-7 sm:w-7 shrink-0 items-center justify-center rounded-md text-muted hover:bg-subtle hover:text-ink"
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
                  {!conn.ftps_enabled && (
                    <div className="flex items-start gap-2 rounded-lg border border-[#FACC15]/60 bg-[#FEFCE8] px-2.5 py-2 text-[11px] text-[#854D0E] dark:bg-[#FACC15]/10 dark:text-[#FDE047]">
                      <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                      <span>
                        FTP đang chạy <strong>không mã hóa</strong>. Nếu camera gửi ảnh qua Internet, nên dùng{' '}
                        <strong>Tailscale / WireGuard VPN</strong> hoặc bật <strong>FTPS</strong> (cấu hình{' '}
                        <code>FTP_TLS_CERT</code> + <code>FTP_TLS_KEY</code>).
                      </span>
                    </div>
                  )}
                  <p className="text-[11px] text-muted">
                    Gợi ý Dahua / Hikvision / Reolink: Vào mục <strong>Event → Motion Detection → Snapshot FTP</strong>, nhập FTP Host/Port/User/Pass ở trên và để Remote Directory là <code>/</code>.
                  </p>
                </div>
              )}
            </Card>
          );
        })}
      </div>

      {roiCamera && (
        <RoiEditorModal
          camera={roiCamera}
          onClose={() => setRoiCamera(null)}
          onSaved={onRefresh}
        />
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Xóa camera?"
        message={`Xóa camera "${deleteTarget?.name}" và toàn bộ sự kiện liên quan?`}
        confirmLabel="Xóa camera"
        danger
        onConfirm={confirmDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
