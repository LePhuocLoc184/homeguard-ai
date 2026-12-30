import React, { useState, useEffect, useCallback } from 'react';
import {
  Bell,
  BellRing,
  Check,
  CheckCheck,
  Settings,
  X,
  VideoOff,
  AlertTriangle,
  ShieldAlert,
  MoonStar,
  BarChart3,
  Smartphone,
  Send,
  Trash2,
  ExternalLink,
  Volume2,
  VolumeX,
  Siren,
  ArrowLeft,
} from 'lucide-react';
import { api } from '../api/client';
import Button from './ui/Button';
import Badge from './ui/Badge';
import Skeleton from './ui/Skeleton';
import EmptyState from './ui/EmptyState';
import SegmentedControl from './ui/SegmentedControl';
import DropdownMenu from './ui/DropdownMenu';
import ConfirmDialog from './ui/ConfirmDialog';
import { formatDateTimeVN, formatTimeVN } from '../utils/datetime';
import {
  detectDeviceContext,
  getDefaultDeviceLabel,
  getNotifSoundEnabled,
  inferPlatform,
  setNotifSoundEnabled,
  urlBase64ToUint8Array,
} from '../utils/webpush';

const FILTER_TABS = [
  { id: 'all', label: 'Tất cả' },
  { id: 'unread', label: 'Chưa đọc' },
  { id: 'critical', label: 'Khẩn cấp' },
  { id: 'reports', label: 'Báo cáo' },
];

const SEVERITY_DOT = {
  critical: '#D94E2D',
  red: '#E95D3A',
  yellow: '#FACC15',
  green: '#34D399',
  info: '#9CA3AF',
};

const CATEGORY_LABEL = {
  alert: 'Cảnh báo',
  fall: 'Té ngã',
  tamper: 'Phá hoại',
  package: 'Kiện hàng',
  sos: 'Khẩn cấp SOS',
  night_watch: 'Night-Watch',
  digest: 'Báo cáo ngày',
  offline: 'Kết nối cam',
  mode: 'Chế độ nhà',
  system: 'Hệ thống',
};

const ACTION_BUTTONS = {
  ack: { label: 'Đã xem', variant: 'secondary' },
  snooze_15m: { label: 'Tạm tắt 15p', variant: 'secondary' },
  mark_fp: { label: 'Báo nhầm', variant: 'secondary' },
  star: { label: 'Lưu sao', variant: 'secondary' },
  nw_night: { label: 'Bật Ban đêm', variant: 'primary' },
  nw_skip: { label: 'Bỏ qua hôm nay', variant: 'secondary' },
  dismiss_sos: { label: 'Tắt SOS', variant: 'danger' },
};

const PREF_ITEMS = [
  ['red', 'Cảnh báo Đỏ'],
  ['fall', 'Nghi té ngã'],
  ['yellow', 'Cảnh báo Vàng'],
  ['tamper_offline', 'Phá hoại / Offline'],
  ['night_watch', 'Night-Watch'],
  ['digest', 'Báo cáo ngày'],
  ['sos', 'SOS khẩn cấp'],
];

export default function NotificationDrawer({
  open,
  onClose,
  isAdmin = false,
  unreadCount = 0,
  onUnreadChange,
  onNavigateDeepLink,
  onToast,
  refreshToken = 0,
}) {
  const [panelView, setPanelView] = useState('list'); // 'list' | 'settings'
  const [tab, setTab] = useState('all');
  const [items, setItems] = useState([]);
  const [nextCursor, setNextCursor] = useState(null);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [actingId, setActingId] = useState('');
  const [clearingBusy, setClearingBusy] = useState(false);
  const [cleanupMenuOpen, setCleanupMenuOpen] = useState(false);
  const [confirmClearAll, setConfirmClearAll] = useState(false);
  const [brokenThumbs, setBrokenThumbs] = useState({});
  const cleanupBtnRef = React.useRef(null);

  // Push settings state
  const [pushInfo, setPushInfo] = useState(null);
  const [devices, setDevices] = useState([]);
  const [subscribing, setSubscribing] = useState(false);
  const [testingPush, setTestingPush] = useState(false);
  const [soundEnabled, setSoundEnabled] = useState(getNotifSoundEnabled);

  const deviceCtx = detectDeviceContext();

  const loadNotifications = useCallback(async (cursor = null, append = false) => {
    if (!append) setLoading(true);
    else setLoadingMore(true);
    try {
      const res = await api.listNotifications({ tab, limit: 30, cursor });
      setItems((prev) => (append ? [...prev, ...(res.items || [])] : res.items || []));
      setNextCursor(res.next_cursor || null);
      if (onUnreadChange) onUnreadChange(res.unread_count ?? 0);
    } catch (err) {
      if (onToast) onToast('error', err.message);
    } finally {
      setLoading(false);
      setLoadingMore(false);
    }
  }, [tab, onUnreadChange, onToast]);

  const loadPushSettings = useCallback(async () => {
    try {
      const [info, devs] = await Promise.all([
        api.getPushPublicKey(),
        api.listPushDevices(),
      ]);
      setPushInfo(info);
      setDevices(devs || []);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    loadNotifications(null, false);
    if (panelView === 'settings') {
      loadPushSettings();
    }
  }, [open, tab, panelView, refreshToken, loadNotifications, loadPushSettings]);

  const handleMarkRead = async (n) => {
    if (n.is_read) return;
    try {
      const res = await api.markNotificationRead(n.id);
      setItems((prev) => prev.map((x) => (x.id === n.id ? { ...x, is_read: true } : x)));
      if (onUnreadChange) onUnreadChange(res.unread_count ?? 0);
    } catch {
      // ignore
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await api.markAllNotificationsRead();
      setItems((prev) => prev.map((x) => ({ ...x, is_read: true })));
      if (onUnreadChange) onUnreadChange(0);
      if (onToast) onToast('success', 'Đã đánh dấu đọc hết thông báo.');
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  const handleDeleteOne = async (n) => {
    try {
      const res = await api.deleteNotification(n.id);
      setItems((prev) => prev.filter((x) => x.id !== n.id));
      if (onUnreadChange && res?.unread_count !== undefined) {
        onUnreadChange(res.unread_count);
      }
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  const handleBulkClear = async (mode, olderThanDays = 7) => {
    setConfirmClearAll(false);
    setClearingBusy(true);
    try {
      const res = await api.clearNotifications({
        mode,
        older_than_days: olderThanDays,
        dry_run: false,
      });
      if (onUnreadChange && res?.unread_count !== undefined) {
        onUnreadChange(res.unread_count);
      }
      await loadNotifications(null, false);
      if (onToast) {
        onToast('success', `Đã dọn ${res.deleted_count || 0} thông báo.`);
      }
    } catch (err) {
      if (onToast) onToast('error', err.message);
    } finally {
      setClearingBusy(false);
    }
  };

  const handleAction = async (n, actionKey) => {
    const busyKey = `${n.id}:${actionKey}`;
    setActingId(busyKey);
    try {
      const res = await api.actOnNotification(n.id, actionKey);
      setItems((prev) =>
        prev.map((x) => (x.id === n.id ? res.notification : x))
      );
      if (onUnreadChange) onUnreadChange(res.unread_count ?? 0);
      if (onToast) onToast('success', res.message_vi || 'Đã xử lý.');
    } catch (err) {
      if (onToast) onToast('error', err.message);
    } finally {
      setActingId('');
    }
  };

  const handleEnablePushHere = async () => {
    if (!deviceCtx.supportsPush) {
      if (onToast) onToast('error', 'Trình duyệt hiện tại chưa hỗ trợ Web Push.');
      return;
    }
    setSubscribing(true);
    try {
      const perm = await Notification.requestPermission();
      if (perm !== 'granted') {
        throw new Error('Bạn chưa cấp quyền Thông báo cho trình duyệt.');
      }
      const keyRes = pushInfo?.vapid_public_key
        ? pushInfo
        : await api.getPushPublicKey();
      const reg = await navigator.serviceWorker.register('/sw.js', { scope: '/' });
      await navigator.serviceWorker.ready;
      const existingSub = await reg.pushManager.getSubscription();
      const sub =
        existingSub ||
        (await reg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: urlBase64ToUint8Array(keyRes.vapid_public_key),
        }));
      const subJson = sub.toJSON();
      await api.subscribePushDevice({
        endpoint: subJson.endpoint,
        p256dh: subJson.keys?.p256dh || '',
        auth: subJson.keys?.auth || '',
        device_label: getDefaultDeviceLabel(deviceCtx),
        platform: inferPlatform(deviceCtx),
      });
      await loadPushSettings();
      if (onToast) onToast('success', 'Đã bật thông báo Web Push cho thiết bị này!');
    } catch (err) {
      if (onToast) onToast('error', err.message);
    } finally {
      setSubscribing(false);
    }
  };

  const handleTestPush = async (deviceId = null) => {
    setTestingPush(true);
    try {
      const res = await api.testWebPush(deviceId);
      await loadNotifications(null, false);
      if (onToast) {
        onToast(
          'success',
          `Đã gửi thông báo thử (đến ${res.delivered_devices || 0} thiết bị Push).`
        );
      }
    } catch (err) {
      if (onToast) onToast('error', err.message);
    } finally {
      setTestingPush(false);
    }
  };

  const handleToggleDevicePref = async (dev, key) => {
    const nextPrefs = { ...(dev.prefs || {}), [key]: !dev.prefs?.[key] };
    try {
      const updated = await api.updatePushDevice(dev.id, { prefs: nextPrefs });
      setDevices((prev) => prev.map((d) => (d.id === dev.id ? updated : d)));
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  const handleDeleteDevice = async (devId) => {
    try {
      await api.deletePushDevice(devId);
      setDevices((prev) => prev.filter((d) => d.id !== devId));
      if (onToast) onToast('info', 'Đã xóa thiết bị Push.');
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  if (!open) return null;

  const isHttpsOk = Boolean(pushInfo?.https_detected || deviceCtx.isSecureOrigin);

  return (
    <div className="no-print fixed inset-0 z-50 flex justify-end">
      {/* Backdrop */}
      <button
        type="button"
        aria-label="Đóng thông báo"
        onClick={onClose}
        className="fixed inset-0 bg-black/40 backdrop-blur-[1px]"
      />

      {/* Desktop Right Slide-Over (~420px) / Mobile 92dvh Bottom Sheet */}
      <aside className="anim-sheet-up sm:anim-drawer-in relative z-10 mt-auto flex h-[92dvh] max-h-[calc(100dvh-env(safe-area-inset-top))] w-full flex-col rounded-t-[22px] border-t border-line bg-surface shadow-elevated sm:mt-0 sm:h-full sm:max-h-none sm:w-[420px] sm:rounded-none sm:border-l sm:border-t-0">
        <div className="mx-auto mt-2 h-1 w-10 shrink-0 rounded-full bg-strong sm:hidden" />
        {/* Header */}
        <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-3 sm:py-3.5">
          <div className="flex items-center gap-2 min-w-0">
            {panelView === 'settings' ? (
              <button
                type="button"
                onClick={() => setPanelView('list')}
                aria-label="Quay lại danh sách"
                className="flex h-10 w-10 sm:h-8 sm:w-8 shrink-0 items-center justify-center rounded-lg border border-line bg-subtle text-ink hover:border-strong"
              >
                <ArrowLeft className="h-4 w-4" />
              </button>
            ) : (
              <Bell className="h-4 w-4 shrink-0 text-ink" />
            )}
            <h2 className="truncate text-sm font-semibold text-ink">
              {panelView === 'settings' ? 'Cài đặt đẩy & iPhone App' : 'Trung tâm Thông báo'}
            </h2>
            {panelView === 'list' && unreadCount > 0 && (
              <span className="rounded-full bg-[#D94E2D] px-2 py-0.5 text-[10px] font-semibold text-white tabular-nums">
                {unreadCount}
              </span>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            {panelView === 'list' && (
              <div className="relative">
                <button
                  ref={cleanupBtnRef}
                  type="button"
                  disabled={clearingBusy}
                  onClick={() => setCleanupMenuOpen((v) => !v)}
                  className="inline-flex min-h-[38px] sm:min-h-[30px] items-center gap-1 rounded-lg border border-line bg-subtle px-2.5 text-[11px] font-medium text-ink hover:border-strong disabled:opacity-50"
                  title="Dọn gọn thông báo"
                >
                  <CheckCheck className="h-3.5 w-3.5" />
                  <span>{clearingBusy ? 'Đang dọn...' : 'Dọn gọn ▾'}</span>
                </button>
                <DropdownMenu
                  open={cleanupMenuOpen}
                  onClose={() => setCleanupMenuOpen(false)}
                  triggerRef={cleanupBtnRef}
                  align="right"
                  widthClass="sm:w-56"
                  ariaLabel="Tùy chọn dọn gọn thông báo"
                >
                  <div className="space-y-1 text-xs">
                    <button
                      type="button"
                      disabled={unreadCount === 0}
                      onClick={() => {
                        setCleanupMenuOpen(false);
                        handleMarkAllRead();
                      }}
                      className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-ink hover:bg-subtle disabled:opacity-45"
                    >
                      <CheckCheck className="h-3.5 w-3.5 text-muted" />
                      <span>Đọc hết tất cả</span>
                    </button>
                    {isAdmin && (
                      <>
                        <div className="my-1 border-t border-line" />
                        <button
                          type="button"
                          onClick={() => {
                            setCleanupMenuOpen(false);
                            handleBulkClear('read');
                          }}
                          className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-ink hover:bg-subtle"
                        >
                          <Trash2 className="h-3.5 w-3.5 text-muted" />
                          <span>Xóa thông báo đã đọc</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setCleanupMenuOpen(false);
                            handleBulkClear('older_than_days', 7);
                          }}
                          className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-ink hover:bg-subtle"
                        >
                          <Trash2 className="h-3.5 w-3.5 text-muted" />
                          <span>Xóa thông báo cũ &gt; 7 ngày</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setCleanupMenuOpen(false);
                            setConfirmClearAll(true);
                          }}
                          className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-[var(--status-danger)] hover:bg-[var(--status-danger-soft)]"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          <span>Xóa tất cả thông báo</span>
                        </button>
                      </>
                    )}
                  </div>
                </DropdownMenu>
              </div>
            )}
            <button
              type="button"
              onClick={() => setPanelView((v) => (v === 'list' ? 'settings' : 'list'))}
              aria-label="Cài đặt thông báo đẩy"
              title="Cài đặt đẩy (iPhone)"
              className={`flex h-10 w-10 sm:h-8 sm:w-8 items-center justify-center rounded-lg border ${
                panelView === 'settings'
                  ? 'border-strong bg-elevated text-ink'
                  : 'border-line bg-surface text-muted hover:text-ink'
              }`}
            >
              <Settings className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Đóng"
              className="flex h-10 w-10 sm:h-8 sm:w-8 items-center justify-center rounded-lg border border-line bg-surface text-muted hover:text-ink"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* LIST VIEW */}
        {panelView === 'list' && (
          <>
            <div className="border-b border-line px-3 sm:px-4 py-2.5">
              <SegmentedControl
                options={FILTER_TABS}
                value={tab}
                onChange={setTab}
                scrollable
                accent
                className="w-full"
              />
            </div>

            <div className="flex-1 overflow-y-auto overscroll-contain px-3 py-3 space-y-2.5 pb-safe">
              {loading ? (
                <div className="space-y-2.5 py-2">
                  <Skeleton className="h-20 w-full" />
                  <Skeleton className="h-20 w-full" />
                  <Skeleton className="h-20 w-full" />
                </div>
              ) : items.length === 0 ? (
                <EmptyState
                  icon={Bell}
                  title="Không có thông báo"
                  description="Chưa có thông báo nào trong mục này."
                />
              ) : (
                items.map((n) => {
                  const dot = SEVERITY_DOT[n.severity] || SEVERITY_DOT.info;
                  const catLabel = CATEGORY_LABEL[n.category] || n.category;
                  const takenMap = n.actions_taken || {};
                  const hasAnyActionTaken = Object.keys(takenMap).length > 0;
                  const isPinnedPrompt =
                    (n.category === 'night_watch' && !hasAnyActionTaken) ||
                    (n.category === 'sos' && !hasAnyActionTaken);

                  return (
                    <div
                      key={n.id}
                      onClick={() => handleMarkRead(n)}
                      className={`rounded-xl border p-3 transition-colors ${
                        isPinnedPrompt
                          ? 'border-[var(--status-danger-border)] bg-[var(--status-danger-soft)]'
                          : n.is_read
                            ? 'border-line bg-surface'
                            : 'border-accent-border bg-accent-soft/50'
                      }`}
                    >
                      <div className="flex items-start gap-2.5">
                        <span
                          className="mt-1.5 h-2 w-2 shrink-0 rounded-full"
                          style={{ backgroundColor: !n.is_read ? 'var(--accent)' : dot }}
                        />

                        <div className="min-w-0 flex-1 space-y-1">
                          <div className="flex flex-wrap items-center justify-between gap-1">
                            <div className="flex items-center gap-1.5">
                              <span className="rounded border border-line bg-surface px-1.5 py-0.5 text-[10px] font-semibold text-ink">
                                {catLabel}
                              </span>
                              {!n.is_read && (
                                <Badge tone="brand">Mới</Badge>
                              )}
                            </div>
                            <div className="flex items-center gap-1.5">
                              <span className="text-[11px] text-muted tabular-nums">
                                {formatTimeVN(n.created_at)}
                              </span>
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleDeleteOne(n);
                                }}
                                aria-label="Xóa thông báo"
                                title="Xóa thông báo này"
                                className="inline-flex h-7 w-7 items-center justify-center rounded-md text-muted hover:bg-subtle hover:text-[var(--status-danger-ink)] transition-colors"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          </div>

                          <div
                            className={`text-xs leading-snug text-ink ${
                              n.is_read ? 'font-medium' : 'font-semibold'
                            }`}
                          >
                            {n.title}
                          </div>

                          {n.body && (
                            <p className="text-[11px] text-muted leading-relaxed whitespace-pre-line line-clamp-4">
                              {n.body}
                            </p>
                          )}
                        </div>

                        {n.thumbnail_url && (
                          <div className="h-12 w-16 shrink-0 overflow-hidden rounded-lg border border-line bg-subtle">
                            {brokenThumbs[n.id] ? (
                              <div className="flex h-full w-full items-center justify-center text-muted">
                                <VideoOff className="h-3.5 w-3.5" />
                              </div>
                            ) : (
                              <img
                                src={n.thumbnail_url}
                                alt={n.title}
                                onError={() =>
                                  setBrokenThumbs((p) => ({ ...p, [n.id]: true }))
                                }
                                className="h-full w-full object-cover"
                              />
                            )}
                          </div>
                        )}
                      </div>

                      {/* Inline Quick Actions */}
                      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                        {hasAnyActionTaken ? (
                          <span className="inline-flex items-center gap-1 rounded-full border border-[#34D399]/50 bg-[#ECFDF5] px-2 py-0.5 text-[10px] font-semibold text-[#065F46] dark:bg-[#34D399]/15 dark:text-[#6EE7B7]">
                            <Check className="h-3 w-3" />
                            <span>Đã xử lý</span>
                          </span>
                        ) : (
                          (n.actions || []).map((act) => {
                            const cfg = ACTION_BUTTONS[act];
                            if (!cfg) return null;
                            const busy = actingId === `${n.id}:${act}`;
                            return (
                              <Button
                                key={act}
                                size="xs"
                                variant={cfg.variant}
                                disabled={Boolean(actingId)}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleAction(n, act);
                                }}
                              >
                                {busy ? '...' : cfg.label}
                              </Button>
                            );
                          })
                        )}

                        {n.deep_link && n.deep_link !== '/?open=notifications' && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleMarkRead(n);
                              if (onNavigateDeepLink) {
                                onNavigateDeepLink(n.deep_link, n.event_id);
                              }
                            }}
                            className="ml-auto inline-flex items-center gap-1 rounded-lg border border-line bg-surface px-2 py-1 text-[11px] font-medium text-ink hover:border-strong"
                          >
                            <span>Mở</span>
                            <ExternalLink className="h-3 w-3" />
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })
              )}

              {nextCursor && (
                <div className="pt-1 text-center">
                  <Button
                    size="xs"
                    variant="secondary"
                    disabled={loadingMore}
                    onClick={() => loadNotifications(nextCursor, true)}
                  >
                    {loadingMore ? 'Đang tải...' : 'Tải thêm thông báo'}
                  </Button>
                </div>
              )}
            </div>
          </>
        )}

        {/* SETTINGS VIEW (iPhone PWA & Web Push) */}
        {panelView === 'settings' && (
          <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4 pb-safe text-xs">
            {/* Smart Environment Check Banner */}
            {!isHttpsOk ? (
              <div className="rounded-xl border border-[#FACC15]/60 bg-[#FEFCE8] p-3 text-[#854D0E] dark:bg-[#FACC15]/12 dark:text-[#FDE047] space-y-1.5">
                <div className="flex items-center gap-1.5 font-semibold">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  <span>Đang mở qua HTTP — Cần HTTPS để đẩy thông báo iPhone/Safari</span>
                </div>
                <p className="leading-relaxed">
                  Thông báo trong Notification Drawer + Chat vẫn hoạt động real-time bình thường. Để nhận Push ra màn hình khóa iPhone, hãy truy cập qua <strong>Tailscale HTTPS</strong> hoặc <strong>Caddy HTTPS</strong>.
                </p>
              </div>
            ) : deviceCtx.isIOS && !deviceCtx.isStandalonePWA ? (
              <div className="rounded-xl border border-line bg-subtle p-3 space-y-2 text-ink">
                <div className="flex items-center gap-1.5 font-semibold">
                  <Smartphone className="h-4 w-4 shrink-0" />
                  <span>Cài lên Màn hình chính iPhone để bật Web Push</span>
                </div>
                <ol className="list-decimal space-y-1 pl-4 text-muted">
                  <li>Chạm nút <strong>Chia sẻ (Share)</strong> ở thanh Safari.</li>
                  <li>Chọn <strong>Thêm vào MH chính (Add to Home Screen)</strong>.</li>
                  <li>Mở biểu tượng <strong>HomeGuard</strong> vừa tạo để bật Push.</li>
                </ol>
              </div>
            ) : (
              <div className="rounded-xl border border-line bg-subtle p-3 space-y-2.5">
                <div className="flex items-center gap-2 font-semibold text-ink">
                  <BellRing className="h-4 w-4 text-[#34D399]" />
                  <span>Sẵn sàng nhận Web Push trên thiết bị này</span>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    disabled={subscribing}
                    onClick={handleEnablePushHere}
                  >
                    <Bell className="h-3.5 w-3.5" />
                    <span>{subscribing ? 'Đang đăng ký...' : 'Bật thông báo trên thiết bị này'}</span>
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={testingPush}
                    onClick={() => handleTestPush(null)}
                  >
                    <Send className="h-3.5 w-3.5" />
                    <span>{testingPush ? 'Đang gửi...' : 'Gửi thông báo thử'}</span>
                  </Button>
                </div>
              </div>
            )}

            {/* In-app audio chime setting (default OFF) */}
            <div className="flex items-center justify-between rounded-xl border border-line bg-surface p-3">
              <div className="flex items-center gap-2">
                {soundEnabled ? (
                  <Volume2 className="h-4 w-4 text-ink" />
                ) : (
                  <VolumeX className="h-4 w-4 text-muted" />
                )}
                <div>
                  <div className="font-semibold text-ink">Âm báo nhẹ khi đang mở app</div>
                  <div className="text-[11px] text-muted">Tùy chọn phát tiếng ting gọn trên trình duyệt</div>
                </div>
              </div>
              <input
                type="checkbox"
                checked={soundEnabled}
                onChange={(e) => {
                  const v = e.target.checked;
                  setSoundEnabled(v);
                  setNotifSoundEnabled(v);
                }}
                className="h-4 w-4"
              />
            </div>

            {/* Registered Push Devices */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold text-ink">
                  Thiết bị đã đăng ký ({devices.length})
                </h3>
                {isHttpsOk && (
                  <Button size="xs" variant="secondary" onClick={() => handleTestPush(null)}>
                    Test tất cả
                  </Button>
                )}
              </div>

              {devices.length === 0 ? (
                <div className="rounded-xl border border-dashed border-line bg-subtle px-3 py-6 text-center text-muted">
                  Chưa có thiết bị nào đăng ký Web Push.
                </div>
              ) : (
                devices.map((dev) => (
                  <div
                    key={dev.id}
                    className="space-y-2.5 rounded-xl border border-line bg-surface p-3"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="truncate font-semibold text-ink">
                          {dev.device_label}
                        </div>
                        <div className="text-[11px] text-muted tabular-nums">
                          {dev.platform} •{' '}
                          {dev.last_success_at
                            ? `Gửi gần nhất: ${formatDateTimeVN(dev.last_success_at)}`
                            : 'Chưa gửi push nào'}
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => handleTestPush(dev.id)}
                          className="min-h-[36px] sm:min-h-0 rounded-lg border border-line bg-subtle px-2.5 py-1 text-[11px] font-medium text-ink hover:border-strong"
                        >
                          Gửi thử
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteDevice(dev.id)}
                          aria-label="Xóa thiết bị"
                          className="flex h-9 w-9 sm:h-7 sm:w-7 items-center justify-center rounded-lg border border-line text-muted hover:border-[#D94E2D] hover:text-[#D94E2D]"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>

                    <div className="flex flex-wrap gap-1.5">
                      {PREF_ITEMS.map(([pKey, pLabel]) => {
                        const on = Boolean(dev.prefs?.[pKey]);
                        return (
                          <button
                            key={pKey}
                            type="button"
                            onClick={() => handleToggleDevicePref(dev, pKey)}
                            className={`rounded-full border px-2 py-0.5 text-[10px] font-medium transition-colors ${
                              on
                                ? 'border-strong bg-elevated text-ink'
                                : 'border-line bg-surface text-muted'
                            }`}
                          >
                            {on ? '✓ ' : ''}
                            {pLabel}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </aside>
      <ConfirmDialog
        open={confirmClearAll}
        title="Xóa tất cả thông báo?"
        message="Toàn bộ thông báo trong Trung tâm Thông báo sẽ bị xóa vĩnh viễn (không ảnh hưởng lịch sử sự kiện và nhật ký bảo mật). Có thể cần xác nhận Sudo."
        confirmLabel="Xóa tất cả"
        danger
        onConfirm={() => handleBulkClear('all')}
        onCancel={() => setConfirmClearAll(false)}
      />
    </div>
  );
}
