import React, { useState, useEffect, useCallback, lazy, Suspense } from 'react';
import {
  Server,
  Trash2,
  Download,
  Shield,
  UserPlus,
  KeyRound,
  RefreshCw,
  Smartphone,
  QrCode,
  Copy,
  Check,
  MonitorSmartphone,
  Cpu,
  Link2,
  ShieldCheck,
  ShieldAlert,
  FileCheck2,
  Upload,
  Send,
  HardDrive,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Database,
  FlaskConical,
  Sparkles,
  Sliders,
  BellOff,
  Store,
  Users,
} from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import ConfirmDialog from './ui/ConfirmDialog';
import SegmentedControl from './ui/SegmentedControl';
import Skeleton from './ui/Skeleton';
import { formatDateTimeVN } from '../utils/datetime';

const TestSimulator = lazy(() => import('./TestSimulator'));

const inputCls =
  'w-full rounded-lg border border-line bg-elevated px-3 py-2 text-xs text-ink placeholder:text-muted/70';

const SCOPE_OPTIONS = [
  ['mode:write', 'Đổi chế độ nhà (iPhone Shortcuts / GPS)'],
  ['camera:read', 'Đọc trạng thái camera'],
  ['health:read', 'Đọc sức khỏe hệ thống'],
];

function SectionTitle({ icon: Icon, color = 'text-muted', children, right }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-center gap-2">
        <Icon className={`h-4 w-4 ${color}`} />
        <h2 className="text-sm font-semibold text-ink">{children}</h2>
      </div>
      {right}
    </div>
  );
}

function Stat({ label, value, warn = false }) {
  return (
    <div
      className={`rounded-xl border p-3 ${
        warn
          ? 'border-[#E95D3A]/45 bg-[#FEF2F2] dark:bg-[#E95D3A]/15'
          : 'border-line bg-subtle/60'
      }`}
    >
      <div className="text-[11px] text-muted">{label}</div>
      <div
        className={`mt-1 truncate text-sm font-semibold tabular-nums ${
          warn ? 'text-[#991B1B] dark:text-[#FCA5A5]' : 'text-ink'
        }`}
      >
        {value}
      </div>
    </div>
  );
}

function QrMatrixSvg({ matrix }) {
  if (!Array.isArray(matrix) || matrix.length === 0) return null;
  const n = matrix.length;
  const pad = 2;
  const size = n + pad * 2;
  return (
    <svg
      viewBox={`0 0 ${size} ${size}`}
      className="h-full w-full"
      shapeRendering="crispEdges"
      role="img"
      aria-label="Mã QR 2FA"
    >
      <rect width={size} height={size} fill="#ffffff" />
      {matrix.map((row, y) =>
        row.map((cell, x) =>
          cell ? <rect key={`${x}-${y}`} x={x + pad} y={y + pad} width={1} height={1} fill="#000000" /> : null
        )
      )}
    </svg>
  );
}

function useCopy() {
  const [copied, setCopied] = useState('');
  const copy = async (key, value) => {
    try {
      await navigator.clipboard.writeText(String(value));
      setCopied(key);
      setTimeout(() => setCopied(''), 1500);
    } catch {
      // clipboard unavailable
    }
  };
  return [copied, copy];
}

const AUDIT_LIMIT = 20;

export default function AdminSystemView({
  currentUser,
  status,
  cameras = [],
  initialSubTab = 'system',
  initialSimulatorCameraId = '',
  onEventCreated,
  onStatusRefresh,
  onToast,
  onUserRefresh,
  themePref,
  onChangeThemePref,
  uiProfile = 'admin',
  onChangeUiProfile,
  fontScale = 'normal',
  onToggleFontScale,
  onChangeFontScale,
}) {
  const isAdmin = currentUser?.role === 'admin';
  const normalizeSubTab = useCallback(
    (raw) => {
      const allowed = isAdmin
        ? ['system', 'security', 'cleanup', 'audit', 'tools']
        : ['security', 'tools'];
      return allowed.includes(raw) ? raw : isAdmin ? 'system' : 'security';
    },
    [isAdmin]
  );
  const [subTab, setSubTab] = useState(() => normalizeSubTab(initialSubTab));
  useEffect(() => {
    if (initialSubTab) setSubTab(normalizeSubTab(initialSubTab));
  }, [initialSubTab, normalizeSubTab]);
  const [copied, copy] = useCopy();

  // Shared
  const [sessions, setSessions] = useState([]);
  const [pwdForm, setPwdForm] = useState({ current_password: '', new_password: '' });

  // 2FA
  const [totpSetup, setTotpSetup] = useState(null);
  const [totpCode, setTotpCode] = useState('');
  const [recoveryCodes, setRecoveryCodes] = useState(null);
  const [confirmDisable2fa, setConfirmDisable2fa] = useState(false);

  // Admin data
  const [health, setHealth] = useState(null);
  const [auditLogs, setAuditLogs] = useState([]);
  const [auditTotal, setAuditTotal] = useState(0);
  const [auditFilter, setAuditFilter] = useState('');
  const [auditOffset, setAuditOffset] = useState(0);
  const [auditVerify, setAuditVerify] = useState(null);
  const [users, setUsers] = useState([]);
  const [newUser, setNewUser] = useState({ username: '', password: '', role: 'viewer' });
  const [apiTokens, setApiTokens] = useState([]);
  const [newToken, setNewToken] = useState({ name: 'iPhone Shortcuts', scopes: ['mode:write'], expires_in_days: 365 });
  const [createdToken, setCreatedToken] = useState(null);

  // Backup & Cleanup
  const [includeSnapshots, setIncludeSnapshots] = useState(false);
  const [backupPass, setBackupPass] = useState('');
  const [restoreFile, setRestoreFile] = useState(null);
  const [restorePass, setRestorePass] = useState('');
  const [verifyResult, setVerifyResult] = useState(null);
  const [confirmRestore, setConfirmRestore] = useState(false);
  const [confirmCleanup, setConfirmCleanup] = useState(false);
  const [orphanResult, setOrphanResult] = useState(null);
  const [confirmOrphanPurge, setConfirmOrphanPurge] = useState(false);
  const [storageSummary, setStorageSummary] = useState(null);
  const [purgeMode, setPurgeMode] = useState('trash');
  const [purgeDays, setPurgeDays] = useState(30);
  const [purgeIncludeStarred, setPurgeIncludeStarred] = useState(false);
  const [purgePreview, setPurgePreview] = useState(null);
  const [confirmEventPurge, setConfirmEventPurge] = useState(false);
  const [notifClearMode, setNotifClearMode] = useState('read');
  const [notifClearDays, setNotifClearDays] = useState(7);
  const [notifPreview, setNotifPreview] = useState(null);
  const [confirmNotifClear, setConfirmNotifClear] = useState(false);
  const [busy, setBusy] = useState('');

  // AI / Escalation settings
  const [aiForm, setAiForm] = useState(null);

  useEffect(() => {
    if (!status) return;
    setAiForm({
      yolo_model_variant: status.yolo_model_variant || 'yolo11n',
      vehicle_plate_hint_enabled: Boolean(status.vehicle_plate_hint_enabled),
      escalation_delay_minutes: status.escalation_delay_minutes ?? 3,
      loitering_threshold_seconds: status.loitering_threshold_seconds ?? 90,
      session_idle_timeout_minutes: status.session_idle_timeout_minutes ?? 60,
      webhook_escalation_url: '',
      vision_api_key: '',
    });
  }, [status]);

  const loadSessions = useCallback(async () => {
    try {
      setSessions(await api.listSessions());
    } catch (err) {
      onToast('error', err.message);
    }
  }, [onToast]);

  const loadAdminData = useCallback(async () => {
    if (!isAdmin) return;
    try {
      const [h, logs, u, toks, stSummary] = await Promise.all([
        api.getSystemHealth(),
        api.listAuditLogs({
          action: auditFilter || undefined,
          limit: AUDIT_LIMIT,
          offset: auditOffset,
        }),
        api.listUsers(),
        api.listApiTokens(),
        api.getStorageSummary(),
      ]);
      setHealth(h);
      setAuditLogs(logs.items || []);
      setAuditTotal(logs.total || 0);
      setUsers(u);
      setApiTokens(toks);
      setStorageSummary(stSummary);
    } catch (err) {
      onToast('error', err.message);
    }
  }, [isAdmin, auditFilter, auditOffset, onToast]);

  useEffect(() => {
    loadSessions();
  }, [loadSessions]);

  useEffect(() => {
    loadAdminData();
  }, [loadAdminData]);

  const run = async (key, fn) => {
    setBusy(key);
    try {
      await fn();
    } catch (err) {
      onToast('error', err.message);
    } finally {
      setBusy('');
    }
  };

  // --- Handlers ---
  const handleChangeOwnPassword = (e) => {
    e.preventDefault();
    run('pwd', async () => {
      const res = await api.changePassword(pwdForm);
      setPwdForm({ current_password: '', new_password: '' });
      onToast('success', res.message || 'Đã đổi mật khẩu.');
      await loadSessions();
    });
  };

  const start2faSetup = () =>
    run('2fa', async () => {
      setRecoveryCodes(null);
      setTotpSetup(await api.setup2fa());
    });

  const confirm2fa = (e) => {
    e.preventDefault();
    run('2fa', async () => {
      const res = await api.enable2fa(totpCode.trim());
      setRecoveryCodes(res.recovery_codes || []);
      setTotpSetup(null);
      setTotpCode('');
      onToast('success', 'Đã bật xác thực 2 lớp (TOTP).');
      if (onUserRefresh) await onUserRefresh();
    });
  };

  const disable2fa = () =>
    run('2fa', async () => {
      setConfirmDisable2fa(false);
      await api.disable2fa();
      onToast('success', 'Đã tắt xác thực 2 lớp.');
      if (onUserRefresh) await onUserRefresh();
    });

  const saveAiSettings = (e) => {
    e.preventDefault();
    run('ai', async () => {
      const payload = {
        yolo_model_variant: aiForm.yolo_model_variant,
        vehicle_plate_hint_enabled: aiForm.vehicle_plate_hint_enabled,
        escalation_delay_minutes: Number(aiForm.escalation_delay_minutes),
        loitering_threshold_seconds: Number(aiForm.loitering_threshold_seconds),
        session_idle_timeout_minutes: Number(aiForm.session_idle_timeout_minutes),
      };
      if (aiForm.webhook_escalation_url.trim()) payload.webhook_escalation_url = aiForm.webhook_escalation_url.trim();
      if (aiForm.vision_api_key.trim()) payload.vision_api_key = aiForm.vision_api_key.trim();
      await api.updateSettings(payload);
      onToast('success', 'Đã lưu cấu hình AI, leo thang cảnh báo & phiên đăng nhập.');
      if (onStatusRefresh) await onStatusRefresh();
      await loadAdminData();
    });
  };

  const handleTestEscalation = () =>
    run('esc', async () => {
      const res = await api.testEscalation();
      const ch = res?.channels ? JSON.stringify(res.channels) : 'OK';
      onToast('success', `Đã gửi thử cảnh báo leo thang: ${ch}`);
    });

  const handleDownloadBackup = () =>
    run('backup', async () => {
      const name = await api.downloadBackup(includeSnapshots, backupPass.trim());
      onToast('success', `Đã tải ${name}`);
      setBackupPass('');
    });

  const handleVerifyBackup = () => {
    if (!restoreFile) {
      onToast('error', 'Chọn file .zip hoặc .hgbackup trước.');
      return;
    }
    run('verify', async () => {
      setVerifyResult(await api.verifyBackup(restoreFile, restorePass));
    });
  };

  const handleRestoreBackup = () =>
    run('restore', async () => {
      setConfirmRestore(false);
      await api.restoreBackup(restoreFile, restorePass);
      onToast('success', 'Đã khôi phục dữ liệu. Tải lại trang để đồng bộ.');
      setRestoreFile(null);
      setRestorePass('');
      setVerifyResult(null);
    });

  const handleCleanup = () =>
    run('cleanup', async () => {
      setConfirmCleanup(false);
      const res = await api.triggerCleanup();
      onToast('success', `Đã dọn ${res.deleted_events} sự kiện cũ (giữ nguyên sự kiện gắn sao).`);
      await loadAdminData();
    });

  const handleOrphanScan = (dryRun) =>
    run('orphan', async () => {
      setConfirmOrphanPurge(false);
      const res = await api.cleanupOrphans(dryRun, 24);
      setOrphanResult(res);
      onToast(
        dryRun ? 'info' : 'success',
        dryRun
          ? `Quét thấy ${res.orphan_count} file mồ côi (${res.freed_mb} MB).`
          : `Đã xóa ${res.deleted_count} file mồ côi, giải phóng ${res.freed_mb} MB.`
      );
      if (!dryRun) await loadAdminData();
    });

  const handleEventPurgePreview = () =>
    run('purge_events', async () => {
      const res = await api.purgeEvents({
        mode: purgeMode,
        older_than_days: Number(purgeDays),
        include_starred: purgeIncludeStarred,
        dry_run: true,
      });
      setPurgePreview(res);
      onToast(
        'info',
        `Dự kiến dọn ${res.matched_events} sự kiện (~${res.estimated_freed_mb} MB, giữ ${res.preserved_starred} gắn sao).`
      );
    });

  const handleEventPurgeExecute = () =>
    run('purge_events', async () => {
      setConfirmEventPurge(false);
      const res = await api.purgeEvents({
        mode: purgeMode,
        older_than_days: Number(purgeDays),
        include_starred: purgeIncludeStarred,
        dry_run: false,
      });
      setPurgePreview(null);
      onToast(
        'success',
        `Đã xóa ${res.deleted_events} sự kiện & ${res.deleted_files} file (~${res.estimated_freed_mb} MB).`
      );
      if (onEventCreated) onEventCreated();
      await loadAdminData();
    });

  const handleNotifClearPreview = () =>
    run('clear_notifs', async () => {
      const res = await api.clearNotifications({
        mode: notifClearMode,
        older_than_days: Number(notifClearDays),
        dry_run: true,
      });
      setNotifPreview(res);
      onToast('info', `Dự kiến xóa ${res.matched_count} thông báo.`);
    });

  const handleNotifClearExecute = () =>
    run('clear_notifs', async () => {
      setConfirmNotifClear(false);
      const res = await api.clearNotifications({
        mode: notifClearMode,
        older_than_days: Number(notifClearDays),
        dry_run: false,
      });
      setNotifPreview(null);
      onToast('success', `Đã xóa ${res.deleted_count} thông báo.`);
      if (onStatusRefresh) onStatusRefresh();
      await loadAdminData();
    });

  const handleCreateUser = (e) => {
    e.preventDefault();
    run('user', async () => {
      await api.createUser(newUser);
      setNewUser({ username: '', password: '', role: 'viewer' });
      onToast('success', 'Đã tạo tài khoản gia đình mới.');
      await loadAdminData();
    });
  };

  const handleCreateToken = (e) => {
    e.preventDefault();
    if (!newToken.scopes.length) {
      onToast('error', 'Chọn ít nhất 1 quyền cho token.');
      return;
    }
    run('token', async () => {
      const res = await api.createApiToken({
        ...newToken,
        expires_in_days: Number(newToken.expires_in_days),
      });
      setCreatedToken(res);
      onToast('success', 'Đã tạo token. Hãy copy ngay — token chỉ hiển thị 1 lần.');
      await loadAdminData();
    });
  };

  const handleVerifyAudit = () =>
    run('audit', async () => {
      const res = await api.verifyAuditChain();
      setAuditVerify(res);
      onToast(res.valid ? 'success' : 'error', res.valid ? 'Nhật ký toàn vẹn.' : `Phát hiện sửa đổi tại bản ghi #${res.broken_at_id}`);
    });

  const fmtUptime = (sec = 0) => `${Math.floor(sec / 3600)}h ${Math.floor((sec % 3600) / 60)}m`;
  const fmtDate = (d) => (d ? formatDateTimeVN(d) : '—');
  const hookUrl = `${window.location.origin}/api/hooks/mode`;
  const tokenForGuide = createdToken?.raw_token || '<TOKEN_MODE_WRITE>';
  const curlSample = `curl -X POST "${hookUrl}" \\\n  -H "Authorization: Bearer ${tokenForGuide}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"house_mode":"away","source_label":"iphone"}'`;

  const tabOptions = isAdmin
    ? [
        { id: 'system', label: 'Hệ thống', icon: Server },
        { id: 'security', label: 'Người dùng & Bảo mật', icon: Shield },
        { id: 'cleanup', label: 'Dọn dẹp & Dung lượng', icon: Trash2 },
        { id: 'audit', label: 'Nhật ký kiểm toán', icon: ShieldCheck },
        { id: 'tools', label: 'Công cụ & Giao diện', icon: Sliders },
      ]
    : [
        { id: 'security', label: 'Tài khoản & Bảo mật', icon: Shield },
        { id: 'tools', label: 'Giao diện', icon: Sliders },
      ];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SegmentedControl
          options={tabOptions}
          value={subTab}
          onChange={setSubTab}
          scrollable
          accent
          className="w-full"
        />
      </div>

      {subTab === 'tools' && (
        <div className="space-y-6">
          <Card className="space-y-4">
            <SectionTitle icon={Sliders} color="text-muted">
              Chế độ giao diện & Trải nghiệm sử dụng
            </SectionTitle>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              {[
                {
                  id: 'family',
                  title: 'Gia đình (Dễ dùng)',
                  desc: 'Ít nút, chữ to rõ, thông báo giữ lâu hơn — phù hợp cho ông bà / người lớn tuổi.',
                  icon: Users,
                  disabled: false,
                },
                {
                  id: 'admin',
                  title: 'Quản trị (Đầy đủ)',
                  desc: 'Đầy đủ biểu đồ, cài đặt ROI, khuôn mặt, lịch trình và nhật ký hệ thống.',
                  icon: Shield,
                  disabled: !isAdmin,
                  badge: !isAdmin ? 'Chỉ Admin' : '',
                },
                {
                  id: 'shop',
                  title: 'Cửa hàng (Sắp bật)',
                  desc: 'Preset theo dõi quầy thu ngân, giờ mở/đóng cửa hàng và lưu lượng khách.',
                  icon: Store,
                  disabled: true,
                  badge: 'Sắp ra mắt',
                },
              ].map((opt) => {
                const Icon = opt.icon;
                const active = uiProfile === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    disabled={opt.disabled || !onChangeUiProfile}
                    onClick={() => {
                      if (!opt.disabled && onChangeUiProfile) {
                        onChangeUiProfile(opt.id);
                        onToast('success', `Đã chuyển sang chế độ ${opt.title}.`);
                      }
                    }}
                    className={`flex flex-col items-start gap-1.5 rounded-xl border p-3.5 text-left transition ${
                      opt.disabled
                        ? 'cursor-not-allowed border-line bg-subtle/60 opacity-60'
                        : active
                          ? 'border-accent bg-accent-soft/50'
                          : 'border-line bg-surface hover:border-strong'
                    }`}
                  >
                    <div className="flex w-full items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-ink">
                        <Icon className="h-4 w-4 text-muted" />
                        <span>{opt.title}</span>
                      </span>
                      {active ? (
                        <Badge tone="brand">Đang bật</Badge>
                      ) : opt.badge ? (
                        <Badge tone="neutral">{opt.badge}</Badge>
                      ) : null}
                    </div>
                    <p className="text-[11px] leading-relaxed text-muted">{opt.desc}</p>
                  </button>
                );
              })}
            </div>

            <div className="grid grid-cols-1 gap-4 border-t border-line pt-4 sm:grid-cols-2">
              {(onChangeFontScale || onToggleFontScale) && (
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="text-xs font-semibold text-ink">Cỡ chữ dễ đọc</div>
                    <div className="text-[11px] text-muted">
                      Phóng to chữ và tăng vùng chạm nút (tối ưu cho điện thoại).
                    </div>
                  </div>
                  <SegmentedControl
                    options={[
                      { id: 'normal', label: 'Vừa' },
                      { id: 'large', label: 'To' },
                      { id: 'xlarge', label: 'Rất to' },
                    ]}
                    value={fontScale}
                    onChange={(v) => {
                      if (v === fontScale) return;
                      if (onChangeFontScale) onChangeFontScale(v);
                      else if (onToggleFontScale) onToggleFontScale();
                    }}
                    accent
                    className="w-52 shrink-0"
                  />
                </div>
              )}

              {themePref && onChangeThemePref && (
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <div className="text-xs font-semibold text-ink">Giao diện Sáng / Tối</div>
                    <div className="text-[11px] text-muted">
                      Warm Clean Paper hoặc Carbon Obsidian.
                    </div>
                  </div>
                  <SegmentedControl
                    options={[
                      { id: 'light', label: 'Sáng' },
                      { id: 'dark', label: 'Tối' },
                      { id: 'system', label: 'Hệ thống' },
                    ]}
                    value={themePref}
                    onChange={onChangeThemePref}
                    accent
                    className="w-56 shrink-0"
                  />
                </div>
              )}
            </div>
          </Card>

          {isAdmin && (
            <Suspense fallback={<Skeleton className="h-64 w-full" />}>
              <TestSimulator
                cameras={cameras}
                initialCameraId={initialSimulatorCameraId}
                telegramHidden={status?.telegram_ui_hidden ?? true}
                onEventCreated={onEventCreated}
              />
            </Suspense>
          )}
        </div>
      )}

      {subTab === 'security' && (
        <>
      {/* ============ ACCOUNT SECURITY (all roles) ============ */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* 2FA */}
        <Card className="space-y-3">
          <SectionTitle
            icon={Smartphone}
            color="text-muted"
            right={
              <Badge tone={currentUser?.totp_enabled ? 'green' : 'yellow'}>
                {currentUser?.totp_enabled ? '2FA đang bật' : '2FA chưa bật'}
              </Badge>
            }
          >
            Xác thực 2 lớp (TOTP)
          </SectionTitle>
          <p className="text-xs text-muted">
            Tương thích Google Authenticator, Apple Passwords, Authy. Mã 6 số đổi mỗi 30 giây.
          </p>

          {recoveryCodes && (
            <div className="space-y-2 rounded-xl border border-[#FACC15]/60 bg-[#FEFCE8] p-3 dark:bg-[#FACC15]/10">
              <div className="text-xs font-semibold text-[#854D0E] dark:text-[#FDE047]">
                8 mã khôi phục dùng 1 lần — lưu ở nơi an toàn, sẽ KHÔNG hiển thị lại.
              </div>
              <div className="grid grid-cols-2 gap-1.5 font-mono text-xs tabular-nums text-ink">
                {recoveryCodes.map((c) => (
                  <code key={c} className="rounded bg-surface/80 px-2 py-1 border border-line">{c}</code>
                ))}
              </div>
              <Button size="xs" variant="secondary" onClick={() => copy('rc', recoveryCodes.join('\n'))}>
                {copied === 'rc' ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                <span>Copy tất cả mã</span>
              </Button>
            </div>
          )}

          {!currentUser?.totp_enabled && !totpSetup && (
            <Button size="sm" onClick={start2faSetup} disabled={busy === '2fa'}>
              <QrCode className="h-3.5 w-3.5" />
              <span>Thiết lập 2FA</span>
            </Button>
          )}

          {totpSetup && (
            <div className="flex flex-col gap-3 sm:flex-row">
              <div className="mx-auto sm:mx-0 h-44 w-44 shrink-0 rounded-xl border border-line bg-white p-2">
                <QrMatrixSvg matrix={totpSetup.qr_matrix} />
              </div>
              <form onSubmit={confirm2fa} className="min-w-0 flex-1 space-y-2">
                <div className="text-[11px] text-muted">Hoặc nhập tay khóa Base32:</div>
                <div className="flex items-center gap-1.5">
                  <code className="min-w-0 flex-1 break-all rounded-lg border border-line bg-canvas/60 px-2 py-1.5 text-xs text-ink">
                    {totpSetup.secret}
                  </code>
                  <button
                    type="button"
                    onClick={() => copy('secret', totpSetup.secret)}
                    className="flex h-9 w-9 sm:h-7 sm:w-7 shrink-0 items-center justify-center rounded-md text-muted hover:bg-subtle hover:text-ink"
                  >
                    {copied === 'secret' ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
                  </button>
                </div>
                <input
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  required
                  maxLength={6}
                  placeholder="Mã 6 số từ ứng dụng"
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, ''))}
                  className={`${inputCls} tabular-nums tracking-[0.3em]`}
                />
                <div className="flex gap-2">
                  <Button type="submit" size="sm" disabled={busy === '2fa' || totpCode.length !== 6}>
                    Xác nhận & Bật
                  </Button>
                  <Button type="button" size="sm" variant="ghost" onClick={() => setTotpSetup(null)}>
                    Hủy
                  </Button>
                </div>
              </form>
            </div>
          )}

          {currentUser?.totp_enabled && (
            <Button size="sm" variant="danger" onClick={() => setConfirmDisable2fa(true)}>
              Tắt 2FA (yêu cầu Sudo)
            </Button>
          )}
        </Card>

        {/* Password */}
        <Card className="space-y-3">
          <SectionTitle icon={KeyRound}>
            Đổi mật khẩu ({currentUser?.username} • {currentUser?.role})
          </SectionTitle>
          <form onSubmit={handleChangeOwnPassword} className="space-y-2.5">
            <input
              type="password"
              required
              autoComplete="current-password"
              placeholder="Mật khẩu hiện tại"
              value={pwdForm.current_password}
              onChange={(e) => setPwdForm({ ...pwdForm, current_password: e.target.value })}
              className={inputCls}
            />
            <input
              type="password"
              required
              minLength={8}
              autoComplete="new-password"
              placeholder="Mật khẩu mới (>= 8 ký tự)"
              value={pwdForm.new_password}
              onChange={(e) => setPwdForm({ ...pwdForm, new_password: e.target.value })}
              className={inputCls}
            />
            <Button type="submit" size="sm" disabled={busy === 'pwd'}>
              Cập nhật mật khẩu
            </Button>
            <p className="text-[11px] text-muted">Đổi mật khẩu sẽ đăng xuất mọi thiết bị khác.</p>
          </form>
        </Card>
      </div>

      {/* Active devices */}
      <Card className="space-y-3">
        <SectionTitle
          icon={MonitorSmartphone}
          color="text-muted"
          right={
            <div className="flex gap-1.5">
              <Button size="xs" variant="ghost" onClick={loadSessions}>
                <RefreshCw className="h-3.5 w-3.5" />
              </Button>
              <Button
                size="xs"
                variant="danger"
                onClick={() =>
                  run('sess', async () => {
                    await api.revokeOtherSessions();
                    onToast('success', 'Đã đăng xuất khỏi mọi thiết bị khác.');
                    await loadSessions();
                  })
                }
              >
                Đăng xuất mọi thiết bị khác
              </Button>
            </div>
          }
        >
          Thiết bị đang đăng nhập ({sessions.length})
        </SectionTitle>
        <div className="divide-y divide-line">
          {sessions.map((s) => (
            <div key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-xs">
              <div className="min-w-0">
                <div className="flex items-center gap-2 font-medium text-ink">
                  <span className="truncate">{s.device_label || 'Thiết bị không rõ'}</span>
                  {s.is_current && <Badge tone="green">Thiết bị này</Badge>}
                </div>
                <div className="text-[11px] text-muted tabular-nums">
                  IP {s.ip_address} • Hoạt động {fmtDate(s.last_seen_at)} • Hết hạn {fmtDate(s.expires_at)}
                </div>
              </div>
              {!s.is_current && (
                <Button
                  size="xs"
                  variant="secondary"
                  onClick={() =>
                    run('sess', async () => {
                      await api.revokeSession(s.id);
                      await loadSessions();
                    })
                  }
                >
                  Thu hồi
                </Button>
              )}
            </div>
          ))}
        </div>
      </Card>
        </>
      )}

      {isAdmin && subTab === 'system' && (
        <>
          {/* ============ SYSTEM & MODEL HEALTH ============ */}
          <Card className="space-y-4">
            <SectionTitle
              icon={Server}
              color="text-muted"
              right={
                <Button variant="ghost" size="xs" onClick={loadAdminData}>
                  <RefreshCw className="h-3.5 w-3.5" />
                </Button>
              }
            >
              Sức khỏe Hệ thống & Model
            </SectionTitle>

            {health && (
              <>
                {health.low_disk_warning && (
                  <div className="flex items-center gap-2 rounded-xl border border-[#E95D3A]/45 bg-[#FEF2F2] px-3 py-2 text-xs text-[#991B1B] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5]">
                    <HardDrive className="h-4 w-4" />
                    Ổ đĩa sắp đầy (còn {health.disk_free_percent}%). Hãy dọn ảnh cũ hoặc giảm RETENTION_DAYS.
                  </div>
                )}
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                  <Stat label="RAM" value={`${health.ram_used_mb}/${health.ram_total_mb} MB`} />
                  <Stat
                    label="Đĩa trống"
                    value={`${health.disk_free_gb} GB (${health.disk_free_percent}%)`}
                    warn={health.low_disk_warning}
                  />
                  <Stat label="Uptime" value={fmtUptime(health.uptime_seconds)} />
                  <Stat label="SQLite / Ảnh" value={`${health.db_size_mb} / ${health.storage_size_mb} MB`} />
                  <Stat label="YOLO đang nạp" value={health.yolo_model} />
                  <Stat label="Face YuNet+SFace" value={health.face_models_ready ? 'Sẵn sàng' : 'Chưa có model'} />
                </div>
                <div className="flex flex-wrap gap-2">
                  <Badge tone={health.encryption_ready ? 'green' : 'yellow'}>
                    {health.encryption_ready ? <ShieldCheck className="h-3 w-3" /> : <ShieldAlert className="h-3 w-3" />}
                    Mã hóa secrets {health.encryption_ready ? 'BẬT (Fernet)' : 'TẮT — thiếu SECRETS_ENCRYPTION_KEY'}
                  </Badge>
                  <Badge tone={health.ftps_enabled ? 'green' : 'yellow'}>
                    FTP {health.ftps_enabled ? 'FTPS (TLS)' : 'không mã hóa'}
                  </Badge>
                  <Badge tone={health.pose_model === 'installed' ? 'green' : 'neutral'}>
                    Pose F10: {health.pose_model || 'not_installed'}
                  </Badge>
                  <Badge tone="indigo">
                    LLM Gate: {health.llm_gate_mode || 'ambiguous_only'}
                  </Badge>
                  <Badge tone="neutral">ENV: {health.app_env}</Badge>
                </div>

                {/* Phase 8 Vision-First & Smart LLM Cascade Cost/Token Telemetry */}
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-5 rounded-xl border border-line bg-subtle p-3 tabular-nums">
                  <div>
                    <div className="text-[11px] text-muted">Quota LLM hôm nay</div>
                    <div className="text-sm font-semibold text-ink">
                      {health.llm_daily_used ?? 0}/{health.llm_daily_max ?? 200}{' '}
                      <span className="text-[10px] font-normal text-muted">
                        (dự trữ RED: {health.llm_reserve_red_calls ?? 25})
                      </span>
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-muted">Tiết kiệm nhờ AI Offline</div>
                    <div className="text-sm font-semibold text-[#065F46] dark:text-[#6EE7B7]">
                      {health.llm_skipped_by_offline_ai ?? 0} lượt
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-muted">Khử trùng Burst / Re-ID</div>
                    <div className="text-sm font-semibold text-ink">
                      {health.llm_skipped_by_dedup ?? 0} lượt
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-muted">Gọi LLM (Tự động / Bấm tay)</div>
                    <div className="text-sm font-semibold text-ink">
                      {health.llm_called_ambiguous ?? 0} / {health.llm_called_manual ?? 0}
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-muted">Lọc đổi sáng IR / Tĩnh</div>
                    <div className="text-sm font-semibold text-ink">
                      {health.skipped_illumination_frames ?? 0} / {health.total_skipped_static_frames ?? 0}
                    </div>
                  </div>
                </div>

                {health.quality_7d && (
                  <div className="space-y-1.5">
                    <div className="text-xs font-medium text-muted">
                      Chất lượng nhận diện 7 ngày ({health.quality_7d.total} sự kiện)
                    </div>
                    <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-elevated">
                      {[
                        ['GREEN', 'bg-emerald-500'],
                        ['YELLOW', 'bg-amber-400'],
                        ['RED', 'bg-rose-500'],
                      ].map(([k, cls]) => (
                        <div
                          key={k}
                          className={cls}
                          style={{
                            width: `${health.quality_7d.total ? (health.quality_7d[k] / health.quality_7d.total) * 100 : 0}%`,
                          }}
                        />
                      ))}
                    </div>
                    <div className="flex flex-wrap gap-3 text-[11px] text-muted tabular-nums">
                      <span className="text-[#065F46] dark:text-[#6EE7B7]">● GREEN {health.quality_7d.GREEN}</span>
                      <span className="text-[#854D0E] dark:text-[#FDE047]">● YELLOW {health.quality_7d.YELLOW}</span>
                      <span className="text-[#991B1B] dark:text-[#FCA5A5]">● RED {health.quality_7d.RED}</span>
                      <span>Báo nhầm {health.quality_7d.false_positive}</span>
                      <span className="text-secondary">Tăng sáng {health.quality_7d.enhanced_count}</span>
                    </div>
                  </div>
                )}

                {health.clock_drifted_cameras?.length > 0 && (
                  <div className="rounded-xl border border-[#FACC15]/60 bg-[#FEFCE8] px-3 py-2 text-xs text-[#854D0E] dark:bg-[#FACC15]/10 dark:text-[#FDE047]">
                    Camera lệch giờ &gt; 2 phút (ảnh hưởng lịch F09/F14):{' '}
                    {health.clock_drifted_cameras
                      .map((c) => `${c.name} (${c.drift_seconds > 0 ? '+' : ''}${c.drift_seconds}s)`)
                      .join(', ')}
                    . Hãy bật NTP trên camera.
                  </div>
                )}
              </>
            )}
          </Card>

          {/* ============ POSTGRESQL & PERFORMANCE HEALTH ============ */}
          {health && (
            <Card className="space-y-4">
              <SectionTitle
                icon={Database}
                color="text-muted"
                right={
                  <Badge tone={health.db_backend === 'postgresql' ? 'green' : 'yellow'}>
                    {health.db_backend === 'postgresql' ? 'PostgreSQL Production' : 'SQLite (Dev fallback)'}
                  </Badge>
                }
              >
                PostgreSQL & Hiệu năng hệ thống
              </SectionTitle>

              {health.db_backend !== 'postgresql' && (
                <div className="rounded-xl border border-[#FACC15]/60 bg-[#FEFCE8] px-3 py-2 text-xs text-[#854D0E] dark:bg-[#FACC15]/10 dark:text-[#FDE047]">
                  Đang chạy SQLite. Khi deploy Cloud VPS, hãy chuyển sang PostgreSQL dual-role bằng{' '}
                  <code>backend/scripts/migrate_sqlite_to_pg.py</code> để có append-only audit_logs và tìm kiếm nhanh.
                </div>
              )}

              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                <Stat label="Runtime Role" value={health.db_role || 'n/a'} />
                <Stat label="SSL / TLS DB" value={health.db_ssl || 'n/a'} />
                <Stat
                  label="Pool (out/in/size)"
                  value={`${health.pool?.checked_out ?? 0}/${health.pool?.checked_in ?? 0}/${health.pool?.size ?? 1}`}
                />
                <Stat
                  label="Cache Hit Ratio"
                  value={health.cache_hit_ratio !== null && health.cache_hit_ratio !== undefined ? `${health.cache_hit_ratio}%` : 'SQLite'}
                />
                <Stat label="Độ trễ SQL TB" value={`${health.avg_query_ms ?? 0} ms`} />
                <Stat
                  label="AI Latency p50 / p95"
                  value={`${health.ai_latency_p50_ms ?? 0} / ${health.ai_latency_p95_ms ?? 0} ms`}
                />
                <Stat
                  label="Skip tĩnh / RateLimit"
                  value={`${health.total_skipped_static_frames ?? 0} / ${health.total_dropped_rate_limit ?? 0}`}
                />
                <Stat
                  label="Queue AI (act/pend)"
                  value={`${health.ai_queue?.active ?? 0}/${health.ai_queue?.pending ?? 0} (max ${health.ai_queue?.max_size ?? 30})`}
                />
                <Stat
                  label="Thumbnails / Rác"
                  value={`${health.thumbnail_count ?? 0} / ${health.trash_count ?? 0}`}
                />
              </div>

              <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted tabular-nums">
                <Badge tone={health.audit_append_only ? 'green' : 'yellow'}>
                  audit_logs {health.audit_append_only ? 'Append-Only (OK)' : 'Chưa khóa UPDATE/DELETE ở DB'}
                </Badge>
                {health.table_rows &&
                  Object.entries(health.table_rows).map(([tbl, cnt]) => (
                    <span key={tbl} className="rounded-lg border border-line bg-elevated px-2 py-0.5">
                      {tbl}: <strong className="text-ink">{cnt}</strong>
                    </span>
                  ))}
                {health.top_tables?.length > 0 &&
                  health.top_tables.map((t) => (
                    <span key={`sz-${t.table}`} className="rounded-lg border border-line bg-subtle px-2 py-0.5">
                      {t.table}: <strong className="text-ink">{t.total_mb} MB</strong>
                    </span>
                  ))}
              </div>
            </Card>
          )}

          {/* ============ AI & ESCALATION SETTINGS ============ */}
          {aiForm && (
            <Card className="space-y-3">
              <SectionTitle icon={Cpu} color="text-muted">
                Model AI, Leo thang cảnh báo & Phiên đăng nhập
              </SectionTitle>
              <form onSubmit={saveAiSettings} className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
                <label className="space-y-1">
                  <span className="text-[11px] text-muted">Model phát hiện YOLO (ONNX CPU)</span>
                  <select
                    value={aiForm.yolo_model_variant}
                    onChange={(e) => setAiForm({ ...aiForm, yolo_model_variant: e.target.value })}
                    className={inputCls}
                  >
                    <option value="yolo11n">yolo11n — siêu nhẹ (VPS 1GB)</option>
                    <option value="yolo11s">yolo11s — chính xác hơn (VPS 2GB+ / PC)</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-[11px] text-muted">Nhắc lại khẩn nếu chưa xác nhận sau (phút)</span>
                  <input
                    type="number"
                    min={1}
                    max={120}
                    value={aiForm.escalation_delay_minutes}
                    onChange={(e) => setAiForm({ ...aiForm, escalation_delay_minutes: e.target.value })}
                    className={`${inputCls} tabular-nums`}
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-[11px] text-muted">Ngưỡng lảng vảng (giây)</span>
                  <input
                    type="number"
                    min={15}
                    max={3600}
                    value={aiForm.loitering_threshold_seconds}
                    onChange={(e) => setAiForm({ ...aiForm, loitering_threshold_seconds: e.target.value })}
                    className={`${inputCls} tabular-nums`}
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-[11px] text-muted">Tự đăng xuất khi không hoạt động (phút)</span>
                  <input
                    type="number"
                    min={5}
                    max={10080}
                    value={aiForm.session_idle_timeout_minutes}
                    onChange={(e) => setAiForm({ ...aiForm, session_idle_timeout_minutes: e.target.value })}
                    className={`${inputCls} tabular-nums`}
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-[11px] text-muted">
                    Discord / Generic Webhook dự phòng {status?.webhook_configured ? '(đã cấu hình — để trống = giữ nguyên)' : ''}
                  </span>
                  <input
                    type="url"
                    placeholder="https://discord.com/api/webhooks/..."
                    value={aiForm.webhook_escalation_url}
                    onChange={(e) => setAiForm({ ...aiForm, webhook_escalation_url: e.target.value })}
                    className={inputCls}
                    autoComplete="off"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-[11px] text-muted">
                    Vision LLM API key (ghi đè .env) — hiện tại: {status?.vision_api_key_masked || 'chưa có'}
                  </span>
                  <input
                    type="password"
                    placeholder="Để trống = giữ nguyên"
                    value={aiForm.vision_api_key}
                    onChange={(e) => setAiForm({ ...aiForm, vision_api_key: e.target.value })}
                    className={inputCls}
                    autoComplete="off"
                  />
                </label>
                <label className="flex items-center gap-2 text-xs text-ink md:col-span-2">
                  <input
                    type="checkbox"
                    checked={aiForm.vehicle_plate_hint_enabled}
                    onChange={(e) => setAiForm({ ...aiForm, vehicle_plate_hint_enabled: e.target.checked })}
                  />
                  <span>Gợi ý biển số xe qua Vision LLM (AI gợi ý, cần đối chiếu ảnh gốc)</span>
                </label>
                <div className="flex flex-wrap gap-2 md:col-span-2 lg:col-span-3">
                  <Button type="submit" size="sm" disabled={busy === 'ai'}>
                    Lưu cấu hình
                  </Button>
                  <Button type="button" size="sm" variant="secondary" onClick={handleTestEscalation} disabled={busy === 'esc'}>
                    <Send className="h-3.5 w-3.5" />
                    <span>Gửi thử cảnh báo leo thang</span>
                  </Button>
                  <span className="self-center text-[11px] text-muted">
                    SMTP Email: {status?.smtp_configured ? 'đã cấu hình' : 'chưa cấu hình (.env)'}
                  </span>
                </div>
              </form>
              <p className="text-[11px] text-muted">
                Đổi model YOLO cần file ONNX tương ứng (chạy <code>backend/scripts/download_yolo_model.py --variant yolo11s</code>); nếu thiếu sẽ tự dùng yolo11n.
              </p>
            </Card>
          )}

          {/* ============ BACKUP & RESTORE ============ */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card className="space-y-3">
              <SectionTitle icon={Download} color="text-muted">
                Sao lưu (Backup)
              </SectionTitle>
              <p className="text-xs text-muted">
                Snapshot SQLite an toàn (không kèm <code>.env</code>). Nhập passphrase để mã hóa thành <code>.hgbackup</code>.
              </p>
              <label className="flex items-center gap-2 text-xs text-ink">
                <input type="checkbox" checked={includeSnapshots} onChange={(e) => setIncludeSnapshots(e.target.checked)} />
                <span>Kèm toàn bộ ảnh snapshots (nặng hơn)</span>
              </label>
              <input
                type="password"
                placeholder="Passphrase mã hóa (tùy chọn, >= 8 ký tự)"
                value={backupPass}
                onChange={(e) => setBackupPass(e.target.value)}
                className={inputCls}
                autoComplete="new-password"
              />
              <div className="flex flex-wrap gap-2">
                <Button size="sm" onClick={handleDownloadBackup} disabled={busy === 'backup'}>
                  <Download className="h-3.5 w-3.5" />
                  <span>{backupPass ? 'Tải .hgbackup (mã hóa)' : 'Tải Backup .zip'}</span>
                </Button>
                <Button variant="danger" size="sm" onClick={() => setConfirmCleanup(true)}>
                  <Trash2 className="h-3.5 w-3.5" />
                  <span>Dọn ảnh cũ ngay</span>
                </Button>
                <Button variant="secondary" size="sm" disabled={busy === 'orphan'} onClick={() => handleOrphanScan(true)}>
                  <HardDrive className="h-3.5 w-3.5" />
                  <span>Quét file mồ côi (Dry-run)</span>
                </Button>
              </div>
              {orphanResult && (
                <div className="rounded-xl border border-line bg-subtle p-3 text-xs space-y-2 tabular-nums">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-ink">
                      Đã quét <strong>{orphanResult.scanned_files}</strong> file • Mồ côi (&gt;{orphanResult.min_age_hours}h):{' '}
                      <strong>{orphanResult.orphan_count}</strong> ({orphanResult.freed_mb} MB)
                    </span>
                    {orphanResult.dry_run && orphanResult.orphan_count > 0 && (
                      <Button size="xs" variant="danger" onClick={() => setConfirmOrphanPurge(true)}>
                        Xóa thật ({orphanResult.orphan_count} file)
                      </Button>
                    )}
                  </div>
                  {orphanResult.sample_paths?.length > 0 && (
                    <div className="max-h-20 overflow-y-auto text-[11px] text-muted">
                      {orphanResult.sample_paths.slice(0, 6).join(', ')}
                    </div>
                  )}
                </div>
              )}
            </Card>

            <Card className="space-y-3">
              <SectionTitle icon={FileCheck2} color="text-emerald-400">
                Kiểm tra / Khôi phục Backup
              </SectionTitle>
              <input
                type="file"
                accept=".zip,.hgbackup"
                onChange={(e) => {
                  setRestoreFile(e.target.files?.[0] || null);
                  setVerifyResult(null);
                }}
                className="block w-full text-xs text-muted file:mr-3 file:rounded-lg file:border-0 file:bg-elevated file:px-3 file:py-1.5 file:text-xs file:text-ink"
              />
              <input
                type="password"
                placeholder="Passphrase (nếu là .hgbackup)"
                value={restorePass}
                onChange={(e) => setRestorePass(e.target.value)}
                className={inputCls}
                autoComplete="off"
              />
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" onClick={handleVerifyBackup} disabled={busy === 'verify'}>
                  <FileCheck2 className="h-3.5 w-3.5" />
                  <span>Kiểm tra file Backup</span>
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  disabled={!restoreFile || busy === 'restore'}
                  onClick={() => setConfirmRestore(true)}
                >
                  <Upload className="h-3.5 w-3.5" />
                  <span>Khôi phục Backup</span>
                </Button>
              </div>
              {verifyResult && (
                <div
                  className={`rounded-xl border px-3 py-2 text-xs tabular-nums ${
                    verifyResult.valid
                      ? 'border-[#34D399]/50 bg-[#ECFDF5] text-[#065F46] dark:bg-[#34D399]/12 dark:text-[#6EE7B7]'
                      : 'border-[#E95D3A]/45 bg-[#FEF2F2] text-[#991B1B] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5]'
                  }`}
                >
                  {verifyResult.valid ? 'File hợp lệ' : 'File lỗi / không toàn vẹn'} •{' '}
                  {verifyResult.encrypted ? 'Đã mã hóa' : 'Không mã hóa'} • {verifyResult.cameras_count} camera •{' '}
                  {verifyResult.events_count} sự kiện • {verifyResult.files_count} file
                </div>
              )}
            </Card>
          </div>
        </>
      )}

      {isAdmin && subTab === 'security' && (
        <>
          {/* ============ AUTOMATION TOKENS & iPHONE SHORTCUTS ============ */}
          <Card className="space-y-4">
            <SectionTitle icon={Link2} color="text-muted">
              Token tự động hóa & iPhone Shortcuts
            </SectionTitle>

            <form onSubmit={handleCreateToken} className="grid grid-cols-1 gap-3 md:grid-cols-4">
              <input
                required
                placeholder="Tên token (vd: iPhone của Bố)"
                value={newToken.name}
                onChange={(e) => setNewToken({ ...newToken, name: e.target.value })}
                className={inputCls}
              />
              <div className="flex flex-wrap items-center gap-1.5 md:col-span-2">
                {SCOPE_OPTIONS.map(([scope, label]) => {
                  const on = newToken.scopes.includes(scope);
                  return (
                    <button
                      key={scope}
                      type="button"
                      title={label}
                      onClick={() =>
                        setNewToken((t) => ({
                          ...t,
                          scopes: on ? t.scopes.filter((s) => s !== scope) : [...t.scopes, scope],
                        }))
                      }
                      className={`rounded-full border px-2.5 py-1 text-[11px] font-medium ${
                        on
                          ? 'border-ink bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)]'
                          : 'border-line text-muted'
                      }`}
                    >
                      {scope}
                    </button>
                  );
                })}
                <input
                  type="number"
                  min={1}
                  max={3650}
                  value={newToken.expires_in_days}
                  onChange={(e) => setNewToken({ ...newToken, expires_in_days: e.target.value })}
                  className="w-20 rounded-lg border border-line bg-elevated px-2 py-1 text-xs tabular-nums text-ink"
                  title="Số ngày hết hạn"
                />
                <span className="text-[11px] text-muted">ngày</span>
              </div>
              <Button type="submit" size="sm" disabled={busy === 'token'}>
                Tạo token
              </Button>
            </form>

            {createdToken?.raw_token && (
              <div className="space-y-1.5 rounded-xl border border-[#FACC15]/60 bg-[#FEFCE8] p-3 dark:bg-[#FACC15]/10">
                <div className="text-xs font-semibold text-[#854D0E] dark:text-[#FDE047]">
                  Token chỉ hiển thị 1 lần — copy ngay vào Shortcuts / Home Assistant.
                </div>
                <div className="flex items-center gap-1.5">
                  <code className="min-w-0 flex-1 break-all rounded bg-canvas/60 px-2 py-1 text-xs text-ink">
                    {createdToken.raw_token}
                  </code>
                  <Button size="xs" variant="secondary" onClick={() => copy('tok', createdToken.raw_token)}>
                    {copied === 'tok' ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                  </Button>
                  <Button size="xs" variant="ghost" onClick={() => setCreatedToken(null)}>
                    Ẩn
                  </Button>
                </div>
              </div>
            )}

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-line text-muted">
                  <tr>
                    <th className="py-2 pr-3">Tên</th>
                    <th className="py-2 pr-3">Prefix</th>
                    <th className="py-2 pr-3">Quyền</th>
                    <th className="py-2 pr-3">Dùng lần cuối</th>
                    <th className="py-2 pr-3">Hết hạn</th>
                    <th className="py-2" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {apiTokens.length === 0 && (
                    <tr>
                      <td colSpan={6} className="py-3 text-center text-muted">Chưa có token nào.</td>
                    </tr>
                  )}
                  {apiTokens.map((t) => (
                    <tr key={t.id}>
                      <td className="py-1.5 pr-3 font-medium text-ink">{t.name}</td>
                      <td className="py-1.5 pr-3"><code className="text-muted">{t.token_prefix}…</code></td>
                      <td className="py-1.5 pr-3">
                        <div className="flex flex-wrap gap-1">
                          {t.scopes.map((s) => <Badge key={s} tone="indigo">{s}</Badge>)}
                        </div>
                      </td>
                      <td className="py-1.5 pr-3 text-muted tabular-nums">{fmtDate(t.last_used_at)}</td>
                      <td className="py-1.5 pr-3 text-muted tabular-nums">{fmtDate(t.expires_at)}</td>
                      <td className="py-1.5 text-right">
                        <Button
                          size="xs"
                          variant="danger"
                          onClick={() =>
                            run('token', async () => {
                              await api.revokeApiToken(t.id);
                              await loadAdminData();
                            })
                          }
                        >
                          Thu hồi
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <details className="group rounded-xl border border-line bg-elevated/50 p-3 text-xs">
              <summary className="flex cursor-pointer list-none items-center justify-between font-semibold text-ink">
                Cẩm nang: tự đổi chế độ nhà bằng iPhone Shortcuts (GPS / Wi-Fi)
                <ChevronDown className="h-4 w-4 transition group-open:rotate-180" />
              </summary>
              <div className="mt-3 space-y-3 text-muted">
                <div className="relative">
                  <pre className="overflow-x-auto rounded-lg bg-canvas/70 p-3 text-[11px] text-ink">{curlSample}</pre>
                  <button
                    type="button"
                    onClick={() => copy('curl', curlSample)}
                    aria-label="Copy curl"
                    className="absolute right-2 top-2 flex h-9 w-9 sm:h-7 sm:w-7 items-center justify-center rounded-md text-muted hover:bg-subtle hover:text-ink"
                  >
                    {copied === 'curl' ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
                  </button>
                </div>
                <ol className="list-decimal space-y-1 pl-5">
                  <li>Tạo token với quyền <code>mode:write</code> ở trên và copy lại.</li>
                  <li>
                    iPhone → <strong>Phím tắt (Shortcuts)</strong> → <strong>Tự động hóa</strong> → <em>Rời đi</em> (vị trí nhà) hoặc{' '}
                    <em>Wi-Fi ngắt kết nối</em>.
                  </li>
                  <li>
                    Thêm tác vụ <strong>Lấy nội dung URL</strong>: URL <code>{hookUrl}</code>, Phương thức <code>POST</code>, Header{' '}
                    <code>Authorization: Bearer &lt;token&gt;</code>, Thân JSON <code>house_mode = away</code>.
                  </li>
                  <li>
                    Tạo thêm 1 tự động hóa <em>Đến nơi</em> / <em>Kết nối Wi-Fi nhà</em> với <code>house_mode = home</code>. Tắt “Hỏi trước khi chạy”.
                  </li>
                </ol>
              </div>
            </details>
          </Card>

          {/* ============ FAMILY ACCOUNTS ============ */}
          <Card className="space-y-4">
            <SectionTitle icon={Shield} color="text-emerald-400">
              Tài khoản gia đình (admin / viewer)
            </SectionTitle>
            <form onSubmit={handleCreateUser} className="grid grid-cols-1 gap-2.5 sm:grid-cols-4">
              <input
                type="text"
                required
                minLength={3}
                placeholder="Username (vd: nguoithan)"
                value={newUser.username}
                onChange={(e) => setNewUser({ ...newUser, username: e.target.value })}
                className={inputCls}
              />
              <input
                type="password"
                required
                minLength={8}
                placeholder="Mật khẩu (>= 8 ký tự)"
                value={newUser.password}
                onChange={(e) => setNewUser({ ...newUser, password: e.target.value })}
                className={inputCls}
                autoComplete="new-password"
              />
              <select
                value={newUser.role}
                onChange={(e) => setNewUser({ ...newUser, role: e.target.value })}
                className={inputCls}
              >
                <option value="viewer">viewer (Chỉ xem & đổi chế độ)</option>
                <option value="admin">admin (Toàn quyền)</option>
              </select>
              <Button type="submit" size="sm" disabled={busy === 'user'}>
                <UserPlus className="h-3.5 w-3.5" />
                <span>Thêm tài khoản</span>
              </Button>
            </form>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-line text-muted">
                  <tr>
                    <th className="py-2 pr-3">Username</th>
                    <th className="py-2 pr-3">Vai trò</th>
                    <th className="py-2 pr-3">2FA</th>
                    <th className="py-2 pr-3">Trạng thái</th>
                    <th className="py-2 pr-3">Đăng nhập cuối</th>
                    <th className="py-2">Thao tác</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td className="py-2 pr-3 font-medium text-ink">{u.username}</td>
                      <td className="py-2 pr-3">
                        <Badge tone={u.role === 'admin' ? 'indigo' : 'neutral'}>{u.role}</Badge>
                      </td>
                      <td className="py-2 pr-3">
                        <Badge tone={u.totp_enabled ? 'green' : 'neutral'}>{u.totp_enabled ? 'Bật' : 'Tắt'}</Badge>
                      </td>
                      <td className="py-2 pr-3">
                        <Badge tone={u.is_active ? 'green' : 'red'}>{u.is_active ? 'Hoạt động' : 'Đã khóa'}</Badge>
                      </td>
                      <td className="py-2 pr-3 text-muted tabular-nums">{fmtDate(u.last_login_at) === '—' ? 'Chưa từng' : fmtDate(u.last_login_at)}</td>
                      <td className="py-2">
                        {u.id !== currentUser.id && (
                          <div className="flex flex-wrap gap-1">
                            <Button
                              size="xs"
                              variant="secondary"
                              onClick={() =>
                                run('user', async () => {
                                  await api.updateUser(u.id, { is_active: !u.is_active });
                                  await loadAdminData();
                                })
                              }
                            >
                              {u.is_active ? 'Khóa' : 'Mở khóa'}
                            </Button>
                            <Button
                              size="xs"
                              variant="secondary"
                              onClick={() =>
                                run('user', async () => {
                                  await api.updateUser(u.id, { role: u.role === 'admin' ? 'viewer' : 'admin' });
                                  await loadAdminData();
                                })
                              }
                            >
                              → {u.role === 'admin' ? 'viewer' : 'admin'}
                            </Button>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}

      {isAdmin && subTab === 'cleanup' && (
        <div className="space-y-6">
          {/* Storage Summary */}
          <Card className="space-y-4">
            <SectionTitle
              icon={HardDrive}
              color="text-muted"
              right={
                <Button size="xs" variant="ghost" onClick={loadAdminData}>
                  <RefreshCw className="h-3.5 w-3.5" />
                  <span>Làm mới</span>
                </Button>
              }
            >
              Tổng quan dung lượng & Dữ liệu hiện có
            </SectionTitle>
            {storageSummary ? (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 tabular-nums">
                <div className="rounded-xl border border-line bg-subtle p-3">
                  <div className="text-[11px] text-muted">Sự kiện</div>
                  <div className="mt-1 text-lg font-semibold text-ink">{storageSummary.events_total}</div>
                  <div className="mt-0.5 text-[11px] text-muted">
                    Đang giữ {storageSummary.events_active} • Thùng rác {storageSummary.events_trashed} • Sao {storageSummary.events_starred}
                  </div>
                </div>
                <div className="rounded-xl border border-line bg-subtle p-3">
                  <div className="text-[11px] text-muted">Ảnh trên đĩa</div>
                  <div className="mt-1 text-lg font-semibold text-ink">{storageSummary.storage_mb} MB</div>
                  <div className="mt-0.5 text-[11px] text-muted">{storageSummary.storage_files_count} tệp trong storage/</div>
                </div>
                <div className="rounded-xl border border-line bg-subtle p-3">
                  <div className="text-[11px] text-muted">Thông báo Web</div>
                  <div className="mt-1 text-lg font-semibold text-ink">{storageSummary.notifications_total}</div>
                  <div className="mt-0.5 text-[11px] text-muted">
                    Chưa đọc {storageSummary.notifications_unread} • Đã đọc {storageSummary.notifications_read}
                  </div>
                </div>
                <div className="rounded-xl border border-line bg-subtle p-3">
                  <div className="text-[11px] text-muted">Nhật ký bảo mật</div>
                  <div className="mt-1 text-lg font-semibold text-ink">{storageSummary.audit_logs_count}</div>
                  <div className="mt-0.5 text-[11px] text-muted">Append-Only (không xóa từ web)</div>
                </div>
              </div>
            ) : (
              <Skeleton className="h-20 w-full" />
            )}
          </Card>

          {/* Event Purge + Disk GC */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card className="space-y-4">
              <SectionTitle icon={Trash2} color="text-rose-400">
                Dọn lịch sử sự kiện & ảnh đính kèm
              </SectionTitle>
              <div className="space-y-3 text-xs">
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                  {[
                    { id: 'trash', label: 'Chỉ dọn Thùng rác' },
                    { id: 'older_than_days', label: 'Cũ hơn N ngày' },
                    { id: 'all', label: 'Xóa toàn bộ sự kiện' },
                  ].map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => {
                        setPurgeMode(m.id);
                        setPurgePreview(null);
                      }}
                      className={`rounded-xl border px-3 py-2 text-left font-medium transition ${
                        purgeMode === m.id
                          ? 'border-accent bg-accent-soft text-accent-text'
                          : 'border-line bg-surface text-ink hover:border-strong'
                      }`}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>

                {purgeMode === 'older_than_days' && (
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-muted">Chọn mốc:</span>
                    {[7, 30, 90].map((d) => (
                      <Button
                        key={d}
                        size="xs"
                        variant={purgeDays === d ? 'primary' : 'secondary'}
                        onClick={() => {
                          setPurgeDays(d);
                          setPurgePreview(null);
                        }}
                      >
                        &gt; {d} ngày
                      </Button>
                    ))}
                  </div>
                )}

                <label className="flex items-center gap-2 text-xs text-ink">
                  <input
                    type="checkbox"
                    checked={purgeIncludeStarred}
                    onChange={(e) => {
                      setPurgeIncludeStarred(e.target.checked);
                      setPurgePreview(null);
                    }}
                  />
                  <span>Bao gồm cả sự kiện đã gắn sao (mặc định luôn giữ lại ảnh quan trọng)</span>
                </label>

                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={busy === 'purge_events'}
                    onClick={handleEventPurgePreview}
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    <span>Xem trước số lượng</span>
                  </Button>
                  <Button
                    size="sm"
                    variant="danger"
                    disabled={busy === 'purge_events'}
                    onClick={() => setConfirmEventPurge(true)}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    <span>Xóa vĩnh viễn (cần Sudo)</span>
                  </Button>
                </div>

                {purgePreview && (
                  <div className="rounded-xl border border-line bg-subtle p-3 tabular-nums text-xs text-ink">
                    Sẽ xóa <strong>{purgePreview.matched_events}</strong> sự kiện (~
                    <strong>{purgePreview.estimated_freed_mb} MB</strong> trên đĩa). Giữ lại{' '}
                    <strong>{purgePreview.preserved_starred}</strong> sự kiện gắn sao.
                  </div>
                )}
              </div>
            </Card>

            <div className="space-y-6">
              <Card className="space-y-3">
                <SectionTitle icon={BellOff} color="text-muted">
                  Dọn Trung tâm Thông báo
                </SectionTitle>
                <div className="flex flex-wrap gap-2">
                  {[
                    { id: 'read', label: 'Thông báo đã đọc' },
                    { id: 'older_than_days', label: 'Cũ hơn 7 ngày' },
                    { id: 'all', label: 'Xóa tất cả thông báo' },
                  ].map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => {
                        setNotifClearMode(m.id);
                        setNotifClearDays(7);
                        setNotifPreview(null);
                      }}
                      className={`rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                        notifClearMode === m.id
                          ? 'border-accent bg-accent-soft text-accent-text'
                          : 'border-line bg-surface text-ink hover:border-strong'
                      }`}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={busy === 'clear_notifs'}
                    onClick={handleNotifClearPreview}
                  >
                    Xem trước
                  </Button>
                  <Button
                    size="sm"
                    variant="danger"
                    disabled={busy === 'clear_notifs'}
                    onClick={() => setConfirmNotifClear(true)}
                  >
                    Xóa thông báo
                  </Button>
                </div>
                {notifPreview && (
                  <div className="rounded-xl border border-line bg-subtle p-2.5 text-xs text-ink tabular-nums">
                    Dự kiến xóa <strong>{notifPreview.matched_count}</strong> thông báo.
                  </div>
                )}
              </Card>

              <Card className="space-y-3">
                <SectionTitle icon={HardDrive} color="text-muted">
                  Dọn file ảnh mồ côi & Theo hạn lưu trữ
                </SectionTitle>
                <p className="text-xs text-muted">
                  Quét các tệp ảnh không còn bản ghi DB (&gt; 24h) hoặc chạy dọn tự động theo <code>RETENTION_DAYS</code> (vẫn giữ sự kiện gắn sao).
                </p>
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={busy === 'orphan'}
                    onClick={() => handleOrphanScan(true)}
                  >
                    <HardDrive className="h-3.5 w-3.5" />
                    <span>Quét file mồ côi (Dry-run)</span>
                  </Button>
                  <Button size="sm" variant="danger" onClick={() => setConfirmCleanup(true)}>
                    <Trash2 className="h-3.5 w-3.5" />
                    <span>Dọn theo hạn lưu trữ</span>
                  </Button>
                </div>
                {orphanResult && (
                  <div className="rounded-xl border border-line bg-subtle p-3 text-xs space-y-2 tabular-nums">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-ink">
                        Mồ côi: <strong>{orphanResult.orphan_count}</strong> file ({orphanResult.freed_mb} MB)
                      </span>
                      {orphanResult.dry_run && orphanResult.orphan_count > 0 && (
                        <Button size="xs" variant="danger" onClick={() => setConfirmOrphanPurge(true)}>
                          Xóa thật ({orphanResult.orphan_count} file)
                        </Button>
                      )}
                    </div>
                  </div>
                )}
              </Card>
            </div>
          </div>

          <Card className="border-line bg-subtle/60">
            <div className="flex items-start gap-3 text-xs">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500" />
              <div className="space-y-1">
                <div className="font-semibold text-ink">
                  Nhật ký bảo mật (audit_logs) được khóa Append-Only SHA-256
                </div>
                <p className="text-muted leading-relaxed">
                  Hiện có <strong>{storageSummary?.audit_logs_count ?? auditTotal}</strong> bản ghi. Tài khoản ứng dụng (<code>homeguard_app</code>) không có quyền sửa/xóa <code>audit_logs</code> nhằm chống xóa dấu vết truy cập. Nếu cần cắt lưu trữ dài hạn sau nhiều năm, quản trị viên thực hiện offline bằng role <code>homeguard_migrator</code>.
                </p>
              </div>
            </div>
          </Card>
        </div>
      )}

      {isAdmin && subTab === 'audit' && (
        <>
          {/* ============ HASH-CHAINED AUDIT LOGS ============ */}
          <Card className="space-y-3">
            <SectionTitle
              icon={ShieldCheck}
              color="text-muted"
              right={
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    value={auditFilter}
                    onChange={(e) => {
                      setAuditFilter(e.target.value);
                      setAuditOffset(0);
                    }}
                    className="rounded-lg border border-line bg-elevated px-3 py-1.5 text-xs text-ink"
                  >
                    <option value="">Tất cả hành động</option>
                    {[
                      'login_success',
                      'login_failed',
                      'enable_2fa',
                      'disable_2fa',
                      'change_house_mode',
                      'create_camera',
                      'delete_camera',
                      'rotate_camera_credentials',
                      'update_settings',
                      'download_backup',
                      'restore_backup',
                      'create_api_token',
                    ].map((a) => (
                      <option key={a} value={a}>{a}</option>
                    ))}
                  </select>
                  <Button size="xs" variant="secondary" onClick={handleVerifyAudit} disabled={busy === 'audit'}>
                    <ShieldCheck className="h-3.5 w-3.5" />
                    <span>Kiểm tra tính toàn vẹn nhật ký</span>
                  </Button>
                </div>
              }
            >
              Nhật ký bảo mật ({auditTotal})
            </SectionTitle>

            {auditVerify && (
              <div
                className={`rounded-xl border px-3 py-2 text-xs tabular-nums ${
                  auditVerify.valid
                    ? 'border-[#34D399]/50 bg-[#ECFDF5] text-[#065F46] dark:bg-[#34D399]/12 dark:text-[#6EE7B7]'
                    : 'border-[#E95D3A]/45 bg-[#FEF2F2] text-[#991B1B] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5]'
                }`}
              >
                {auditVerify.valid ? (
                  <>
                    Toàn vẹn: đã xác minh {auditVerify.checked_count}/{auditVerify.total_count} bản ghi • Head SHA-256:{' '}
                    <code className="break-all">{auditVerify.head_hash}</code>
                  </>
                ) : (
                  <>
                    CẢNH BÁO: chuỗi hash bị phá vỡ tại bản ghi #{auditVerify.broken_at_id} (đã kiểm{' '}
                    {auditVerify.checked_count}/{auditVerify.total_count}). Có thể DB đã bị sửa/xóa trái phép.
                  </>
                )}
              </div>
            )}

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-line text-muted">
                  <tr>
                    <th className="py-2 pr-3">Thời gian</th>
                    <th className="py-2 pr-3">Tài khoản</th>
                    <th className="py-2 pr-3">Hành động</th>
                    <th className="py-2 pr-3">Đối tượng</th>
                    <th className="py-2 pr-3">IP</th>
                    <th className="py-2 pr-3">Chi tiết</th>
                    <th className="py-2">Hash</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {auditLogs.map((log) => (
                    <tr key={log.id}>
                      <td className="whitespace-nowrap py-1.5 pr-3 text-muted tabular-nums">{fmtDate(log.created_at)}</td>
                      <td className="py-1.5 pr-3 font-medium text-ink">{log.username}</td>
                      <td className="py-1.5 pr-3">
                        <Badge tone={log.success ? 'neutral' : 'red'}>{log.action}</Badge>
                      </td>
                      <td className="py-1.5 pr-3 text-muted">{log.target}</td>
                      <td className="py-1.5 pr-3 text-muted tabular-nums">{log.ip_address}</td>
                      <td className="max-w-xs truncate py-1.5 pr-3 text-muted" title={log.detail}>{log.detail}</td>
                      <td className="py-1.5">
                        <code className="text-[10px] text-muted" title={log.entry_hash}>
                          {(log.entry_hash || '').slice(0, 10)}
                        </code>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-xs text-muted tabular-nums">
              <span>
                Hiển thị {auditTotal === 0 ? 0 : auditOffset + 1}–{Math.min(auditOffset + auditLogs.length, auditTotal)} / {auditTotal} bản ghi
              </span>
              <div className="flex items-center gap-1.5">
                <Button
                  size="xs"
                  variant="secondary"
                  disabled={auditOffset === 0}
                  onClick={() => setAuditOffset((o) => Math.max(0, o - AUDIT_LIMIT))}
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  <span>Trước</span>
                </Button>
                <span className="px-2 text-ink font-medium">
                  Trang {Math.floor(auditOffset / AUDIT_LIMIT) + 1} / {Math.max(1, Math.ceil(auditTotal / AUDIT_LIMIT))}
                </span>
                <Button
                  size="xs"
                  variant="secondary"
                  disabled={auditOffset + AUDIT_LIMIT >= auditTotal}
                  onClick={() => setAuditOffset((o) => o + AUDIT_LIMIT)}
                >
                  <span>Sau</span>
                  <ChevronRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          </Card>
        </>
      )}

      <ConfirmDialog
        open={confirmEventPurge}
        title="Xóa vĩnh viễn sự kiện & ảnh?"
        message={
          purgeMode === 'all'
            ? 'Toàn bộ lịch sử sự kiện và ảnh liên quan sẽ bị xóa vĩnh viễn khỏi DB và đĩa (trừ ảnh gắn sao nếu không chọn xóa kèm).'
            : purgeMode === 'trash'
              ? 'Dọn vĩnh viễn tất cả sự kiện đang nằm trong Thùng rác và xóa tệp ảnh đính kèm.'
              : `Xóa vĩnh viễn sự kiện cũ hơn ${purgeDays} ngày và tệp ảnh đính kèm.`
        }
        confirmLabel="Xác nhận xóa"
        danger
        onConfirm={handleEventPurgeExecute}
        onCancel={() => setConfirmEventPurge(false)}
      />
      <ConfirmDialog
        open={confirmNotifClear}
        title="Xóa thông báo?"
        message={
          notifClearMode === 'all'
            ? 'Xóa toàn bộ thông báo trong Trung tâm Thông báo (cần xác nhận Sudo). Nhật ký bảo mật audit_logs không bị ảnh hưởng.'
            : notifClearMode === 'read'
              ? 'Xóa các thông báo đã đọc.'
              : `Xóa các thông báo cũ hơn ${notifClearDays} ngày.`
        }
        confirmLabel="Xóa thông báo"
        danger
        onConfirm={handleNotifClearExecute}
        onCancel={() => setConfirmNotifClear(false)}
      />

      <ConfirmDialog
        open={confirmCleanup}
        title="Dọn ảnh & sự kiện cũ ngay?"
        message="Xóa các sự kiện và ảnh vượt quá RETENTION_DAYS, nhưng vẫn GIỮ LẠI toàn bộ sự kiện đã gắn sao (Starred)."
        confirmLabel="Dọn ngay"
        danger
        onConfirm={handleCleanup}
        onCancel={() => setConfirmCleanup(false)}
      />
      <ConfirmDialog
        open={confirmOrphanPurge}
        title="Xóa các file ảnh mồ côi?"
        message={`Xóa vĩnh viễn ${orphanResult?.orphan_count || 0} file không còn tham chiếu trong DB (cũ > 24h), giải phóng ${orphanResult?.freed_mb || 0} MB.`}
        confirmLabel="Xóa file mồ côi"
        danger
        onConfirm={() => handleOrphanScan(false)}
        onCancel={() => setConfirmOrphanPurge(false)}
      />
      <ConfirmDialog
        open={confirmRestore}
        title="Khôi phục dữ liệu từ Backup?"
        message="Toàn bộ dữ liệu SQLite hiện tại sẽ bị thay thế bằng nội dung trong file backup. Nên tải 1 bản backup hiện tại trước khi khôi phục."
        confirmLabel="Khôi phục"
        danger
        onConfirm={handleRestoreBackup}
        onCancel={() => setConfirmRestore(false)}
      />
      <ConfirmDialog
        open={confirmDisable2fa}
        title="Tắt xác thực 2 lớp?"
        message={
          (status?.telegram_ui_hidden ?? true)
            ? 'Tài khoản sẽ chỉ còn bảo vệ bằng mật khẩu. Admin sẽ nhận cảnh báo bảo mật qua Trung tâm Thông báo & Web Push.'
            : 'Tài khoản sẽ chỉ còn bảo vệ bằng mật khẩu. Admin sẽ nhận cảnh báo bảo mật qua Telegram.'
        }
        confirmLabel="Tắt 2FA"
        danger
        onConfirm={disable2fa}
        onCancel={() => setConfirmDisable2fa(false)}
      />
    </div>
  );
}
