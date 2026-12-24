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
} from 'lucide-react';
import { api } from '../api/client';
import RoiEditorModal from './RoiEditorModal';
import ConfirmDialog from './ui/ConfirmDialog';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import { remainingMinutesFromUtc } from '../utils/datetime';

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
  auto_enhance_low_light: true,
  package_watch_enabled: false,
  tracked_classes: ['person', 'car', 'motorcycle', 'backpack', 'handbag', 'suitcase'],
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
}) {
  const [form, setForm] = useState(EMPTY_FORM);
  const [editingId, setEditingId] = useState(null);
  const [roiCamera, setRoiCamera] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [revealedSecrets, setRevealedSecrets] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [copiedKey, setCopiedKey] = useState('');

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
        confidence_threshold: Number(form.confidence_threshold),
        cooldown_seconds: Number(form.cooldown_seconds),
        heartbeat_enabled: Boolean(form.heartbeat_enabled),
        offline_timeout_minutes: Number(form.offline_timeout_minutes),
        fall_detection_enabled: Boolean(form.fall_detection_enabled),
        auto_enhance_low_light: Boolean(form.auto_enhance_low_light),
        package_watch_enabled: Boolean(form.package_watch_enabled),
        tracked_classes: form.tracked_classes.includes('person')
          ? form.tracked_classes
          : ['person', ...form.tracked_classes],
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
      auto_enhance_low_light: cam.auto_enhance_low_light ?? true,
      package_watch_enabled: cam.package_watch_enabled ?? false,
      tracked_classes: cam.tracked_classes?.length ? cam.tracked_classes : EMPTY_FORM.tracked_classes,
    });
    setError('');
  };

  const handleRotate = async (camId) => {
    try {
      await api.rotateCameraCredentials(camId, true, true);
      if (onToast) onToast('success', 'Đã cấp lại mật khẩu FTP & Ingest Token mới.');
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

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      {isAdmin && (
        <div className="lg:col-span-4">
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
                    }}
                    className="rounded-lg p-1 text-muted hover:text-ink"
                  >
                    <X className="h-4 w-4" />
                  </button>
                )}
              </div>

              {error && (
                <div className="rounded-xl border border-[#E95D3A]/45 bg-[#FEF2F2] px-3 py-2 text-xs text-[#991B1B] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5]">
                  {error}
                </div>
              )}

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

              {!editingId && (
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
              )}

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
                    className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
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
                    className="w-full rounded-xl border border-line bg-elevated px-3 py-2 text-sm text-ink"
                  />
                </div>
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
                    className="w-full rounded-xl border border-line bg-elevated px-2.5 py-1.5 text-xs text-ink"
                  />
                </div>
              </div>

              <div className="rounded-xl border border-line bg-elevated/60 p-2.5 space-y-1">
                <label className="flex items-center gap-2 text-xs font-medium text-ink">
                  <input
                    type="checkbox"
                    checked={form.fall_detection_enabled}
                    onChange={(e) => setForm({ ...form, fall_detection_enabled: e.target.checked })}
                  />
                  <span>F10: Phát hiện nghi vấn té ngã</span>
                </label>
                <p className="text-[11px] text-muted">
                  Ảnh đơn chỉ hỗ trợ cảnh báo sớm, có thể có báo nhầm ở một số góc chụp.
                </p>
              </div>

              <div className="rounded-xl border border-line bg-elevated/60 p-2.5 space-y-2">
                <label className="flex items-center gap-2 text-xs font-medium text-ink">
                  <input
                    type="checkbox"
                    checked={form.auto_enhance_low_light}
                    onChange={(e) => setForm({ ...form, auto_enhance_low_light: e.target.checked })}
                  />
                  <Sparkles className="h-3.5 w-3.5 text-cyan-400" />
                  <span>Tự tăng sáng ban đêm / ngược sáng (CLAHE + Gamma)</span>
                </label>
                <label className="flex items-center gap-2 text-xs font-medium text-ink">
                  <input
                    type="checkbox"
                    checked={form.package_watch_enabled}
                    onChange={(e) => setForm({ ...form, package_watch_enabled: e.target.checked })}
                  />
                  <Package className="h-3.5 w-3.5 text-amber-400" />
                  <span>Canh hàng giao / vật để lại trước cửa</span>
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
                <p className="text-[11px] text-muted">
                  Bỏ chọn Chó/Mèo để thú cưng không gây báo nhầm ban đêm. "Người" luôn được theo dõi.
                </p>
              </div>

              <Button type="submit" disabled={submitting} className="w-full">
                <Plus className="h-4 w-4" />
                <span>{editingId ? 'Lưu thay đổi' : 'Thêm Camera'}</span>
              </Button>
            </form>
          </Card>
        </div>
      )}

      <div className={`${isAdmin ? 'lg:col-span-8' : 'lg:col-span-12'} space-y-4`}>
        {cameras.map((cam) => {
          const conn = cam.connection_info;
          const showSec = Boolean(revealedSecrets[cam.id]);
          const isSnoozed = remainingMinutesFromUtc(cam.snoozed_until, nowMs) > 0;
          const maintMins = remainingMinutesFromUtc(cam.maintenance_until, nowMs);

          return (
            <Card key={cam.id} className="space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-base font-semibold text-ink">{cam.name}</h3>
                    <Badge tone={cam.is_active ? 'green' : 'neutral'}>
                      {cam.is_active ? 'Đang bật' : 'Đã tắt'}
                    </Badge>
                    {cam.heartbeat_enabled && (
                      <Badge tone={cam.is_offline ? 'red' : 'indigo'}>
                        {cam.is_offline ? 'OFFLINE' : 'ONLINE'}
                      </Badge>
                    )}
                    {cam.fall_detection_enabled && <Badge tone="purple">F10 Té ngã</Badge>}
                    {cam.auto_enhance_low_light && <Badge tone="indigo">Tăng sáng đêm</Badge>}
                    {cam.package_watch_enabled && <Badge tone="yellow">Canh hàng giao</Badge>}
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
                  <p className="mt-0.5 text-xs text-muted">
                    ID: <code>{cam.id}</code>
                    {cam.location ? ` • ${cam.location}` : ''} • Conf: {cam.confidence_threshold} • Cooldown:{' '}
                    {cam.cooldown_seconds}s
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
                    title="Chế độ Bảo trì 1 giờ (tạm tắt báo Telegram)"
                  >
                    <Wrench className="h-3.5 w-3.5" />
                    <span>{maintMins > 0 ? 'Tắt bảo trì' : 'Bảo trì 1h'}</span>
                  </Button>
                  {isAdmin && (
                    <>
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
                      <Button size="xs" variant="secondary" onClick={() => startEdit(cam)}>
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
                          className="shrink-0 rounded p-1 text-muted hover:text-ink"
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
