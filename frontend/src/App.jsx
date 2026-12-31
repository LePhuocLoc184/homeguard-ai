import React, { useState, useEffect, useCallback, useRef, lazy, Suspense } from 'react';
import {
  LayoutDashboard,
  History,
  BarChart3,
  Camera,
  Users,
  CalendarClock,
  MessageSquareText,
  Shield,
  Settings,
  Sun,
  Moon,
  LogOut,
  Search,
  PanelLeftClose,
  PanelLeftOpen,
  Home,
  Plane,
  MoonStar,
  Video,
  Maximize2,
  Lock,
  Unlock,
  LayoutGrid,
  WifiOff,
  ChevronDown,
  Briefcase,
  Siren,
  Bell,
  Type,
  Sliders,
} from 'lucide-react';
import { api, setUnauthorizedHandler, setSudoRequiredHandler } from './api/client';
import { formatTimeVN, parseServerDate, remainingMinutesFromUtc } from './utils/datetime';
import { playGentleAlertBeep, syncAppBadge } from './utils/webpush';
import {
  applyThemePreference,
  getStoredThemePreference,
  resolveTheme,
  subscribeSystemThemeChange,
} from './utils/theme';
import useUiProfile from './hooks/useUiProfile';
import { getModeLabel, getUiProfileConfig } from './data/uiLabels';
import LoginScreen from './components/LoginScreen';
import CommandCenter from './components/CommandCenter';
import SudoModal from './components/SudoModal';
import CommandPalette from './components/CommandPalette';
import SegmentedControl from './components/ui/SegmentedControl';
import HoldSosButton from './components/ui/HoldSosButton';
import DropdownMenu from './components/ui/DropdownMenu';
import Modal from './components/ui/Modal';
import ToastContainer from './components/ui/Toast';
import Skeleton from './components/ui/Skeleton';
import ErrorBoundary from './components/ui/ErrorBoundary';
import BrandLogo from './components/ui/BrandLogo';

// Route-level Code Splitting for secondary & heavy views
const AnalyticsView = lazy(() => import('./components/AnalyticsView'));
const EventTimeline = lazy(() => import('./components/EventTimeline'));
const CameraManager = lazy(() => import('./components/CameraManager'));
const FaceManager = lazy(() => import('./components/FaceManager'));
const ScheduleManager = lazy(() => import('./components/ScheduleManager'));
const AssistantChat = lazy(() => import('./components/AssistantChat'));
const AdminSystemView = lazy(() => import('./components/AdminSystemView'));
const RoiEditorModal = lazy(() => import('./components/RoiEditorModal'));
const WallboardModal = lazy(() => import('./components/WallboardModal'));
const NotificationDrawer = lazy(() => import('./components/NotificationDrawer'));

const PRIMARY_NAV = [
  { id: 'overview', label: 'Tổng quan', icon: LayoutDashboard },
  { id: 'timeline', label: 'Sự kiện', icon: History },
  { id: 'cameras', label: 'Camera', icon: Camera },
  { id: 'faces', label: 'Khuôn mặt', icon: Users },
  { id: 'schedules', label: 'Lịch trình', icon: CalendarClock },
  { id: 'analytics', label: 'Phân tích', icon: BarChart3 },
  { id: 'assistant', label: 'Quản gia AI', icon: MessageSquareText },
];

const SYSTEM_NAV = [{ id: 'system', label: 'Quản trị & Cài đặt', icon: Settings }];
const NAV_ITEMS = [...PRIMARY_NAV, ...SYSTEM_NAV];
const MOBILE_ADMIN_NAV = [
  { ...PRIMARY_NAV[0], mobileLabel: 'Tổng quan' },
  { ...PRIMARY_NAV[1], mobileLabel: 'Sự kiện' },
  { ...PRIMARY_NAV[2], mobileLabel: 'Camera' },
  { ...PRIMARY_NAV[6], mobileLabel: 'Hỏi đáp' },
];
const MOBILE_FAMILY_NAV = [
  { ...PRIMARY_NAV[0], id: 'overview', mobileLabel: 'Trang chủ' },
  { ...PRIMARY_NAV[1], id: 'timeline', mobileLabel: 'Nhật ký' },
  { ...PRIMARY_NAV[6], id: 'assistant', mobileLabel: 'Hỏi đáp' },
];

const MODE_OPTIONS = [
  { id: 'home', label: 'Ở nhà', desc: 'Tắt báo động khu chung', icon: Home, dotColor: '#34D399' },
  { id: 'away', label: 'Vắng nhà', desc: 'Báo động toàn diện', icon: Plane, dotColor: '#E95D3A' },
  { id: 'night', label: 'Ngủ đêm', desc: 'Giám sát sân & cổng', icon: MoonStar, dotColor: '#FACC15' },
  { id: 'guest', label: 'Có khách', desc: 'Cổng nhẹ, vùng cấm Đỏ', icon: Users, dotColor: '#FBB089' },
  { id: 'vacation', label: 'Du lịch', desc: 'Siết tối đa + digest 07:30', icon: Briefcase, dotColor: '#D94E2D' },
];

function readSidebarPref() {
  try {
    return localStorage.getItem('hg_sidebar_collapsed') === 'true';
  } catch {
    return false;
  }
}

const THEME_OPTIONS = [
  { id: 'light', label: 'Sáng' },
  { id: 'dark', label: 'Tối' },
  { id: 'system', label: 'Hệ thống' },
];

export default function App() {
  const [authState, setAuthState] = useState({
    loading: true,
    needsSetup: false,
    authenticated: false,
    user: null,
  });

  const [activeTab, setActiveTab] = useState('overview');
  const [timelineNav, setTimelineNav] = useState(null);
  const [eventSummary, setEventSummary] = useState(null);
  const [notifDrawerOpen, setNotifDrawerOpen] = useState(false);
  const [unreadNotifs, setUnreadNotifs] = useState(0);
  const [notifRefreshToken, setNotifRefreshToken] = useState(0);
  const [todayHourly, setTodayHourly] = useState([]);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(readSidebarPref);
  const [themePref, setThemePref] = useState(getStoredThemePreference);
  const [resolvedTheme, setResolvedTheme] = useState(() =>
    resolveTheme(getStoredThemePreference())
  );
  const darkMode = resolvedTheme === 'dark';
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [accountMenuOpen, setAccountMenuOpen] = useState(false);
  const [modeMenuOpen, setModeMenuOpen] = useState(false);

  const [status, setStatus] = useState(null);
  const [cameras, setCameras] = useState([]);
  const [recentEvents, setRecentEvents] = useState([]);
  const [updatingMode, setUpdatingMode] = useState(false);
  const [eventRefreshToken, setEventRefreshToken] = useState(0);
  const [sseConnected, setSseConnected] = useState(false);
  const [sseBannerVisible, setSseBannerVisible] = useState(false);
  const [roiModalCam, setRoiModalCam] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [wallboardOpen, setWallboardOpen] = useState(false);
  const [sudoOpen, setSudoOpen] = useState(false);
  const [sudoUntil, setSudoUntil] = useState(null);
  const [panicBanner, setPanicBanner] = useState(null);
  const [simulatorCameraId, setSimulatorCameraId] = useState('');
  const [adminSubTab, setAdminSubTab] = useState('system');
  const [lastConnectionEvent, setLastConnectionEvent] = useState(null);
  const [, setClockTick] = useState(0);
  const sudoResolverRef = useRef(null);
  const accountTriggerRef = useRef(null);
  const modeTriggerRef = useRef(null);

  const {
    uiProfile,
    setUiProfile,
    isFamilyMode,
    fontScale,
    setFontScale,
    cycleFontScale,
    toggleFontScale,
  } = useUiProfile(authState.user?.role);

  useEffect(() => {
    if (isFamilyMode && !['overview', 'timeline', 'assistant'].includes(activeTab)) {
      setActiveTab('overview');
    }
  }, [isFamilyMode, activeTab]);

  // Ensure transient menus/modals never keep an invisible/dark backdrop stuck across tab or profile transitions
  useEffect(() => {
    setModeMenuOpen(false);
    setAccountMenuOpen(false);
    setMobileMenuOpen(false);
    setPaletteOpen(false);
  }, [activeTab, uiProfile]);

  const requestSudo = useCallback(
    () =>
      new Promise((resolve) => {
        if (sudoResolverRef.current) sudoResolverRef.current(false);
        sudoResolverRef.current = resolve;
        setSudoOpen(true);
      }),
    []
  );

  const finishSudo = (ok) => {
    setSudoOpen(false);
    if (ok) setSudoUntil(Date.now() + 5 * 60 * 1000);
    const resolve = sudoResolverRef.current;
    sudoResolverRef.current = null;
    if (resolve) resolve(ok);
  };

  useEffect(() => {
    setSudoRequiredHandler(requestSudo);
    return () => setSudoRequiredHandler(null);
  }, [requestSudo]);

  useEffect(() => {
    const hasPending = Boolean(status?.pending_house_mode && status?.pending_mode_at);
    const hasPanic = Boolean(status?.panic_active_until);
    if (!sudoUntil && !hasPending && !hasPanic) return undefined;
    const t = setInterval(() => {
      if (sudoUntil && Date.now() > sudoUntil) setSudoUntil(null);
      setClockTick((n) => n + 1);
    }, 1000);
    return () => clearInterval(t);
  }, [sudoUntil, status?.pending_house_mode, status?.pending_mode_at, status?.panic_active_until]);

  const addToast = useCallback(
    (type, message, opts = {}) => {
      const id = Date.now() + Math.random();
      const duration = opts.durationMs || (isFamilyMode ? 7000 : 4500);
      setToasts((prev) => [
        ...prev.slice(-3),
        {
          id,
          type,
          message,
          durationMs: duration,
          actionLabel: opts.actionLabel || '',
          onAction: opts.onAction || null,
        },
      ]);
      setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, duration);
    },
    [isFamilyMode]
  );

  // Theme & preference persistence (Light / Dark / System)
  useEffect(() => {
    setResolvedTheme(applyThemePreference(themePref));
    if (themePref !== 'system') return undefined;
    return subscribeSystemThemeChange(() => {
      setResolvedTheme(applyThemePreference('system'));
    });
  }, [themePref]);

  const toggleQuickTheme = () => {
    setThemePref(darkMode ? 'light' : 'dark');
  };

  useEffect(() => {
    try {
      localStorage.setItem('hg_sidebar_collapsed', String(sidebarCollapsed));
    } catch {
      // ignore
    }
  }, [sidebarCollapsed]);

  // Ctrl+K shortcut
  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const checkAuth = useCallback(async () => {
    try {
      const res = await api.getAuthStatus();
      if (res.sudo_active && res.sudo_until) {
        const parsedSudo = parseServerDate(res.sudo_until);
        if (parsedSudo) setSudoUntil(parsedSudo.getTime());
      }
      setAuthState({
        loading: false,
        needsSetup: res.needs_setup,
        authenticated: res.authenticated,
        user: res.user,
      });
    } catch {
      setAuthState((prev) => ({ ...prev, loading: false }));
    }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setAuthState((prev) => ({ ...prev, authenticated: false, user: null }));
    });
    checkAuth();
  }, [checkAuth]);

  const loadAll = useCallback(async () => {
    if (!authState.authenticated) return;
    try {
      const [sys, cams, evs, sum, ana] = await Promise.all([
        api.getStatus(),
        api.listCameras(),
        api.listEvents({ limit: 40 }),
        api.getEventSummary().catch(() => null),
        api.getAnalytics(1).catch(() => null),
      ]);
      setStatus(sys);
      setUnreadNotifs(sys?.unread_notifications || 0);
      setCameras(cams);
      setRecentEvents(evs.items || []);
      if (sum) setEventSummary(sum);
      const hourly = ana?.today_hourly?.length ? ana.today_hourly : sum?.today_hourly;
      if (hourly) setTodayHourly(hourly);
    } catch (err) {
      addToast('error', err.message);
    }
  }, [authState.authenticated, addToast]);

  const applyDeepLink = useCallback((deepLinkStr, eventIdOverride = null) => {
    try {
      const url = new URL(deepLinkStr || '/', window.location.origin);
      const tabParam = url.searchParams.get('tab');
      const openParam = url.searchParams.get('open');
      const evParam = eventIdOverride || url.searchParams.get('eventId');
      if (openParam === 'notifications') {
        setNotifDrawerOpen(true);
      }
      if (tabParam) {
        const mappedTab =
          tabParam === 'events'
            ? 'timeline'
            : tabParam === 'simulator'
              ? 'system'
              : tabParam;
        if (tabParam === 'simulator') setAdminSubTab('tools');
        if (NAV_ITEMS.some((n) => n.id === mappedTab)) {
          setActiveTab(mappedTab);
          if (mappedTab === 'timeline' && evParam) {
            setTimelineNav({
              nonce: Date.now() + Math.random(),
              resetFilters: true,
              eventId: Number(evParam),
            });
          }
          setNotifDrawerOpen(false);
        }
      } else if (evParam) {
        setActiveTab('timeline');
        setTimelineNav({
          nonce: Date.now() + Math.random(),
          resetFilters: true,
          eventId: Number(evParam),
        });
        setNotifDrawerOpen(false);
      }
    } catch {
      // ignore invalid deep links
    }
  }, []);

  useEffect(() => {
    syncAppBadge(unreadNotifs);
  }, [unreadNotifs]);

  useEffect(() => {
    if (!authState.authenticated) return undefined;
    if (window.location.search) {
      applyDeepLink(window.location.href);
    }
    if (!('serviceWorker' in navigator)) return undefined;
    const onSwMessage = (ev) => {
      if (ev.data?.type === 'HG_OPEN_DEEP_LINK') {
        applyDeepLink(ev.data.deep_link, ev.data.event_id);
      }
    };
    navigator.serviceWorker.addEventListener('message', onSwMessage);
    return () => navigator.serviceWorker.removeEventListener('message', onSwMessage);
  }, [authState.authenticated, applyDeepLink]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!authState.authenticated || sseConnected) {
      setSseBannerVisible(false);
      return undefined;
    }
    const timer = setTimeout(() => setSseBannerVisible(true), 2200);
    return () => clearTimeout(timer);
  }, [authState.authenticated, sseConnected]);

  // Keep latest callbacks in refs so SSE EventSource never reconnects on ui_profile/toast changes
  const addToastRef = useRef(addToast);
  const loadAllRef = useRef(loadAll);
  const applyDeepLinkRef = useRef(applyDeepLink);
  useEffect(() => {
    addToastRef.current = addToast;
  }, [addToast]);
  useEffect(() => {
    loadAllRef.current = loadAll;
  }, [loadAll]);
  useEffect(() => {
    applyDeepLinkRef.current = applyDeepLink;
  }, [applyDeepLink]);

  // Real-time SSE subscription
  useEffect(() => {
    if (!authState.authenticated) return undefined;
    let es = null;
    let closed = false;
    let retryTimer = null;
    let refreshTimer = null;

    const scheduleLoadAll = () => {
      if (closed) return;
      if (refreshTimer) clearTimeout(refreshTimer);
      refreshTimer = setTimeout(() => {
        refreshTimer = null;
        loadAllRef.current?.();
      }, 250);
    };

    const connect = () => {
      if (closed) return;
      es = new EventSource('/api/stream/events', { withCredentials: true });
      es.onopen = () => setSseConnected(true);
      es.addEventListener('connected', () => setSseConnected(true));
      es.addEventListener('new_notification', (e) => {
        try {
          const payload = JSON.parse(e.data);
          if (payload.unread_count !== undefined) {
            setUnreadNotifs(Number(payload.unread_count || 0));
          }
          const n = payload.notification;
          if (n) {
            playGentleAlertBeep(n.severity);
            addToastRef.current?.(
              n.severity === 'red' || n.severity === 'critical' ? 'error' : 'info',
              `${n.title}${n.body ? ` — ${n.body.slice(0, 72)}` : ''}`,
              {
                durationMs: 5500,
                actionLabel: 'Xem',
                onAction: () => {
                  if (n.event_id) applyDeepLinkRef.current?.(n.deep_link, n.event_id);
                  else setNotifDrawerOpen(true);
                },
              }
            );
          }
          setNotifRefreshToken((x) => x + 1);
        } catch {
          // ignore
        }
      });
      es.addEventListener('notification_badge', (e) => {
        try {
          const payload = JSON.parse(e.data);
          if (payload.unread_count !== undefined) {
            setUnreadNotifs(Number(payload.unread_count || 0));
          }
          setNotifRefreshToken((x) => x + 1);
        } catch {
          // ignore
        }
      });
      es.addEventListener('new_event', () => {
        setEventRefreshToken((n) => n + 1);
        scheduleLoadAll();
      });
      es.addEventListener('mode_changed', () => scheduleLoadAll());
      es.addEventListener('mode_pending', () => scheduleLoadAll());
      es.addEventListener('presence_updated', () => scheduleLoadAll());
      es.addEventListener('panic', (e) => {
        try {
          const payload = JSON.parse(e.data);
          setPanicBanner(payload);
          addToastRef.current?.(
            'error',
            `[SOS KHẨN CẤP] Kích hoạt bởi ${payload.triggered_by || 'người dùng'}!`
          );
        } catch {
          // ignore
        }
        scheduleLoadAll();
      });
      es.addEventListener('panic_cleared', () => {
        setPanicBanner(null);
        setStatus((s) => (s ? { ...s, panic_active_until: null } : s));
        addToastRef.current?.('info', 'Đã tắt trạng thái khẩn cấp SOS.');
        scheduleLoadAll();
      });
      es.addEventListener('camera_updated', () => scheduleLoadAll());
      es.addEventListener('camera_connection_event', (e) => {
        try {
          const payload = JSON.parse(e.data);
          setLastConnectionEvent(payload);
          if (payload.status === 'ftp_test_ok') {
            addToastRef.current?.('success', `${payload.camera_name}: ${payload.detail}`);
          } else if (payload.status === 'auth_failed' || payload.status === 'corrupt_image') {
            addToastRef.current?.('error', `${payload.camera_name}: ${payload.detail}`);
          }
        } catch {
          // ignore
        }
        scheduleLoadAll();
      });
      es.addEventListener('tamper_alert', (e) => {
        try {
          const payload = JSON.parse(e.data);
          addToastRef.current?.(
            'error',
            `[PHÁ HOẠI] ${payload.camera_name}: ${payload.reason_vi || 'Kiểm tra camera!'}`
          );
        } catch {
          // ignore
        }
        scheduleLoadAll();
      });
      es.onerror = () => {
        setSseConnected(false);
        es?.close();
        if (!closed) {
          retryTimer = setTimeout(connect, 4000);
        }
      };
    };

    connect();
    return () => {
      closed = true;
      if (retryTimer) clearTimeout(retryTimer);
      if (refreshTimer) clearTimeout(refreshTimer);
      es?.close();
      setSseConnected(false);
    };
  }, [authState.authenticated]);

  const handleModeChange = async (mode, opts = {}) => {
    const prevStatus = status;
    setUpdatingMode(true);
    if (!opts.delaySeconds) {
      setStatus((s) => (s ? { ...s, house_mode: mode } : s));
    }
    try {
      const updated = await api.setHouseMode(mode, opts);
      setStatus(updated);
      if (opts.delaySeconds > 0) {
        addToast(
          'info',
          `Đếm ngược ${opts.delaySeconds}s trước khi chuyển sang ${mode.toUpperCase()}.`
        );
      } else {
        addToast('success', `Đã chuyển chế độ nhà sang ${mode.toUpperCase()}`);
      }
    } catch (err) {
      setStatus(prevStatus);
      addToast('error', err.message);
    } finally {
      setUpdatingMode(false);
    }
  };

  const handleCancelPending = async () => {
    try {
      const updated = await api.cancelPendingMode();
      setStatus(updated);
      addToast('info', 'Đã hủy đếm ngược chuyển chế độ.');
    } catch (err) {
      addToast('error', err.message);
    }
  };

  const handleTriggerPanic = async (note = '') => {
    try {
      const res = await api.triggerPanic(note);
      setPanicBanner({
        triggered_by: res.triggered_by,
        note,
        panic_active_until: res.panic_active_until,
        snapshot_urls: res.snapshot_urls || [],
      });
      addToast('error', 'SOS KHẨN CẤP đã được phát qua đa kênh!');
      await loadAll();
    } catch (err) {
      addToast('error', err.message);
    }
  };

  const handleClearPanic = async () => {
    try {
      await api.clearPanic();
      setPanicBanner(null);
      setStatus((s) => (s ? { ...s, panic_active_until: null } : s));
      addToast('success', 'Đã tắt báo động SOS.');
      await loadAll();
    } catch (err) {
      addToast('error', err.message);
    }
  };

  const handleNavigate = (tabId, opts = {}) => {
    if (tabId === 'simulator') {
      setAdminSubTab('tools');
      setActiveTab('system');
      setMobileMenuOpen(false);
      return;
    }
    if (tabId === 'system' && opts.subTab) {
      setAdminSubTab(opts.subTab);
    } else if (tabId === 'system') {
      setAdminSubTab('system');
    }
    if (tabId === 'timeline') {
      const hasAnyOpt = Object.keys(opts || {}).length > 0;
      setTimelineNav({
        nonce: Date.now() + Math.random(),
        resetFilters: opts.resetFilters !== undefined ? Boolean(opts.resetFilters) : hasAnyOpt,
        cameraId: opts.cameraId ?? '',
        alertLevel: opts.alertLevel ?? '',
        date: opts.date ?? '',
        hour: opts.hour ?? null,
        hourStart: opts.hourStart ?? null,
        hourEnd: opts.hourEnd ?? null,
        quickFilter: opts.quickFilter ?? '',
        eventId: opts.eventId ?? null,
      });
    }
    setActiveTab(tabId);
    setMobileMenuOpen(false);
  };

  const handleLogout = async () => {
    setAccountMenuOpen(false);
    await api.logout();
    setAuthState((prev) => ({ ...prev, authenticated: false, user: null }));
  };

  if (authState.loading) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-canvas text-sm text-muted">
        <BrandLogo size="xl" showText={false} />
        <span>Đang khởi tạo HomeGuard AI...</span>
      </div>
    );
  }

  if (!authState.authenticated) {
    return (
      <LoginScreen
        needsSetup={authState.needsSetup}
        onSuccess={(user) =>
          setAuthState({ loading: false, needsSetup: false, authenticated: true, user })
        }
      />
    );
  }

  const isAdmin = authState.user?.role === 'admin';
  const profileCfg = getUiProfileConfig(uiProfile);
  const visiblePrimaryNav = PRIMARY_NAV.filter((n) => profileCfg.navIds.includes(n.id)).map((n) => ({
    ...n,
    label: profileCfg.navLabels[n.id] || n.label,
  }));
  const visibleSystemNav = isFamilyMode
    ? []
    : SYSTEM_NAV.map((n) => ({
        ...n,
        label: profileCfg.navLabels[n.id] || n.label,
      }));
  const visibleNavItems = [...visiblePrimaryNav, ...visibleSystemNav];
  const mobileNavList = isFamilyMode ? MOBILE_FAMILY_NAV : MOBILE_ADMIN_NAV;
  const secondaryActive = !isFamilyMode && !mobileNavList.some((item) => item.id === activeTab);
  const userInitial = (authState.user?.username || 'A').slice(0, 1).toUpperCase();

  const handleToggleUiProfile = async () => {
    setAccountMenuOpen(false);
    if (!isFamilyMode) {
      setUiProfile('family');
      addToast('info', 'Đã chuyển sang Giao diện Gia đình (Đơn giản, dễ đọc).');
      return;
    }
    if (!isAdmin) return;
    if (!sudoUntil) {
      const ok = await requestSudo();
      if (!ok) return;
    }
    setUiProfile('admin');
    addToast('success', 'Đã chuyển sang Giao diện Quản trị (Đầy đủ).');
  };

  const renderSidebarItem = (item) => {
    const Icon = item.icon;
    const active = activeTab === item.id;
    return (
      <button
        key={item.id}
        type="button"
        onClick={() => handleNavigate(item.id)}
        title={item.label}
        className={`pressable group relative flex min-h-[40px] w-full items-center rounded-[10px] border py-2 text-[13px] transition-colors duration-150 ${
          sidebarCollapsed ? 'justify-center px-0' : 'gap-2.5 px-3'
        } ${
          active
            ? 'border-accent-border bg-accent-soft font-semibold text-accent-text'
            : 'border-transparent font-medium text-muted hover:bg-subtle hover:text-ink'
        }`}
      >
        {active && !sidebarCollapsed && (
          <span
            aria-hidden="true"
            className="absolute inset-y-2 left-1 w-[3px] rounded-full bg-accent"
          />
        )}
        <Icon
          className={`h-4 w-4 shrink-0 ${active ? 'text-accent-text' : ''}`}
          strokeWidth={active ? 2 : 1.75}
        />
        {!sidebarCollapsed ? (
          <span className="truncate">{item.label}</span>
        ) : (
          <span
            role="tooltip"
            className="pointer-events-none fixed left-[74px] z-50 hidden whitespace-nowrap rounded-lg border border-line bg-surface px-2.5 py-1 text-xs font-medium text-ink shadow-elevated group-hover:block group-focus-visible:block"
          >
            {item.label}
          </span>
        )}
      </button>
    );
  };

  const currentModeObj =
    MODE_OPTIONS.find((m) => m.id === (status?.house_mode || 'home')) || MODE_OPTIONS[0];
  const onlineCamCount = Math.max(
    0,
    (status?.active_cameras || 0) - (status?.offline_cameras || 0)
  );
  const totalCamCount = status?.active_cameras || 0;
  const sudoRemainingLabel = (() => {
    if (!sudoUntil) return '';
    const s = Math.max(0, Math.round((sudoUntil - Date.now()) / 1000));
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  })();

  return (
    <div className="flex min-h-[100dvh] w-full overflow-x-clip bg-canvas text-ink md:h-[100dvh] md:overflow-hidden">
      {/* Desktop Locked-Height Collapsible Sidebar (`Đăng xuất` always anchored at bottom of viewport) */}
      <aside
        className={`hidden md:flex md:h-full md:shrink-0 md:flex-col border-r border-line bg-surface transition-[width] duration-200 ease-out-expo ${
          sidebarCollapsed ? 'w-[68px]' : 'w-[240px]'
        }`}
      >
        <div
          className={`flex shrink-0 border-b border-line ${
            sidebarCollapsed
              ? 'flex-col items-center justify-center gap-2 py-2.5'
              : 'h-[58px] items-center justify-between px-4'
          }`}
        >
          <div className="flex items-center gap-2.5 overflow-hidden">
            <BrandLogo
              size="sm"
              title="HomeGuard"
              accentText="AI"
              collapsed={sidebarCollapsed}
            />
          </div>
          <button
            type="button"
            onClick={() => setSidebarCollapsed((v) => !v)}
            aria-label={sidebarCollapsed ? 'Mở rộng thanh bên' : 'Thu gọn thanh bên'}
            title={sidebarCollapsed ? 'Mở rộng thanh bên' : 'Thu gọn thanh bên'}
            className="pressable flex h-7 w-7 shrink-0 items-center justify-center rounded-[8px] text-muted hover:bg-hoverbg hover:text-ink"
          >
            {sidebarCollapsed ? (
              <PanelLeftOpen className="h-4 w-4" />
            ) : (
              <PanelLeftClose className="h-4 w-4" />
            )}
          </button>
        </div>

        <nav className="flex-1 min-h-0 overflow-y-auto px-3 py-4 space-y-6">
          <div className="space-y-1">
            {!sidebarCollapsed && (
              <div className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-[0.06em] text-caption">
                {isFamilyMode ? 'Gia đình' : 'Giám sát'}
              </div>
            )}
            {visiblePrimaryNav.map(renderSidebarItem)}
          </div>

          {visibleSystemNav.length > 0 && (
            <div className="space-y-1">
              {!sidebarCollapsed && (
                <div className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-[0.06em] text-caption">
                  Hệ thống
                </div>
              )}
              {visibleSystemNav.map(renderSidebarItem)}
            </div>
          )}
        </nav>

        <div className="shrink-0 border-t border-[var(--border-hairline)] p-3">
          <button
            type="button"
            onClick={handleLogout}
            title="Đăng xuất"
            className={`pressable flex min-h-[40px] w-full items-center rounded-[10px] py-2 text-[13px] font-medium text-muted hover:bg-subtle hover:text-ink ${
              sidebarCollapsed ? 'justify-center px-0' : 'gap-2.5 px-3'
            }`}
          >
            <LogOut className="h-4 w-4 shrink-0" strokeWidth={1.75} />
            {!sidebarCollapsed && <span>Đăng xuất</span>}
          </button>
        </div>
      </aside>

      {/* Main Content Column (sticky/fixed topbar + independent scrollable <main>) */}
      <div className="flex min-w-0 flex-1 flex-col md:min-h-0 pb-[calc(5.75rem+env(safe-area-inset-bottom))] md:pb-0">
        {/* Sticky/Static Glass Topbar */}
        <header className="glass-chrome pt-safe sticky top-0 md:static shrink-0 z-30 flex min-h-[58px] items-center justify-between gap-2 border-b border-line px-3 sm:px-5 lg:px-7">
          {/* Left: Mobile Brand / Family Label or Desktop Command Search */}
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <div className="relative flex h-[34px] w-[34px] shrink-0 items-center justify-center md:hidden">
              <BrandLogo size="sm" showText={false} />
              <span
                aria-hidden="true"
                title={sseConnected ? 'Real-time SSE đang kết nối' : 'Đang kết nối lại SSE...'}
                className={`absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full border-2 border-surface ${
                  sseConnected ? 'bg-[var(--status-safe)]' : 'bg-[var(--status-warn)]'
                }`}
              />
            </div>

            {isFamilyMode ? (
              <div className="flex min-w-0 items-center gap-2">
                <span className="truncate text-sm font-semibold text-ink md:hidden">
                  HomeGuard
                </span>
                <span className="hidden md:inline-flex items-center gap-1.5 rounded-full border border-accent-border bg-accent-soft px-2.5 py-1 text-xs font-medium text-accent-text">
                  <Home className="h-3.5 w-3.5" />
                  <span>Chế độ Gia đình</span>
                </span>
                <span className="hidden sm:inline-flex items-center gap-1.5 text-xs text-muted">
                  <span
                    className={`h-2 w-2 rounded-full ${
                      sseConnected ? 'anim-live-pulse bg-[var(--status-safe)]' : 'bg-[var(--status-warn)]'
                    }`}
                  />
                  <span>{getModeLabel(status?.house_mode || 'home', 'family')}</span>
                </span>
              </div>
            ) : (
              <>
                <span className="truncate text-sm font-semibold text-ink sm:hidden">
                  HomeGuard
                </span>
                <button
                  type="button"
                  onClick={() => setPaletteOpen(true)}
                  aria-label="Tìm kiếm nhanh (Ctrl+K)"
                  className="pressable hidden sm:flex min-h-[36px] min-w-0 flex-1 max-w-[260px] lg:max-w-[300px] items-center justify-between gap-2 rounded-[10px] border border-line bg-subtle px-3 text-xs text-muted transition-colors hover:border-accent-border hover:text-ink"
                >
                  <span className="flex min-w-0 items-center gap-2 truncate">
                    <Search className="h-3.5 w-3.5 shrink-0 text-accent-text" />
                    <span className="truncate">Tìm kiếm…</span>
                  </span>
                  <kbd className="hidden md:inline shrink-0 rounded border border-line bg-surface px-1.5 py-0.5 text-[10px] font-medium text-caption">
                    Ctrl+K
                  </kbd>
                </button>
              </>
            )}
          </div>

          {/* Right Clusters */}
          <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
            {isFamilyMode ? (
              <>
                <button
                  type="button"
                  onClick={toggleQuickTheme}
                  aria-label="Đổi giao diện Sáng / Tối"
                  title={darkMode ? 'Đang bật nền Tối — Bấm để sang Sáng' : 'Đang bật nền Sáng — Bấm để sang Tối'}
                  className="pressable inline-flex min-h-[42px] sm:min-h-[36px] items-center gap-1.5 whitespace-nowrap rounded-[10px] border border-line bg-surface px-2.5 sm:px-3 text-xs font-semibold text-ink shadow-[var(--shadow-sm)] hover:border-accent-border hover:bg-subtle"
                >
                  {darkMode ? (
                    <Sun className="h-3.5 w-3.5 shrink-0 text-[var(--status-warn)]" strokeWidth={1.9} />
                  ) : (
                    <Moon className="h-3.5 w-3.5 shrink-0 text-accent-text" strokeWidth={1.9} />
                  )}
                  <span className="hidden xs:inline sm:inline">
                    {darkMode ? 'Nền tối' : 'Nền sáng'}
                  </span>
                </button>
                <button
                  type="button"
                  onClick={cycleFontScale}
                  className={`pressable inline-flex min-h-[42px] sm:min-h-[36px] items-center gap-1.5 whitespace-nowrap rounded-[10px] border px-2.5 sm:px-3 text-xs font-semibold transition-colors ${
                    fontScale !== 'normal'
                      ? 'border-accent-border bg-accent-soft text-accent-text'
                      : 'border-line bg-surface text-ink shadow-[var(--shadow-sm)] hover:border-accent-border'
                  }`}
                  title="Đổi cỡ chữ (Vừa / To / Rất to)"
                >
                  <Type className="h-3.5 w-3.5 shrink-0" />
                  <span>
                    Chữ: {fontScale === 'xlarge' ? 'Rất to' : fontScale === 'large' ? 'To' : 'Vừa'}
                  </span>
                </button>
              </>
            ) : (
              <>
                {/* Cluster 2: Unified Mode Switcher Popover */}
                <div className="relative">
                  <button
                    ref={modeTriggerRef}
                    type="button"
                    disabled={updatingMode}
                    onClick={() => setModeMenuOpen((o) => !o)}
                    aria-expanded={modeMenuOpen}
                    aria-haspopup="menu"
                    className="pressable inline-flex min-h-[40px] sm:min-h-[36px] shrink-0 items-center gap-1.5 sm:gap-2 whitespace-nowrap rounded-[10px] border border-line bg-surface px-2.5 sm:px-3 py-1.5 text-xs font-semibold text-ink shadow-[var(--shadow-sm)] hover:border-accent-border disabled:opacity-50"
                  >
                    <span
                      className="h-2 w-2 shrink-0 rounded-full"
                      style={{ backgroundColor: currentModeObj.dotColor }}
                    />
                    <span>{currentModeObj.label}</span>
                    <ChevronDown className="h-3.5 w-3.5 text-muted" />
                  </button>

                  <DropdownMenu
                    open={modeMenuOpen}
                    onClose={() => setModeMenuOpen(false)}
                    triggerRef={modeTriggerRef}
                    widthClass="sm:w-72"
                    ariaLabel="Chọn chế độ giám sát"
                  >
                    <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-[0.06em] text-caption">
                      Chế độ giám sát
                    </div>
                    <div className="space-y-1">
                      {MODE_OPTIONS.map((opt) => {
                        const ModeIcon = opt.icon;
                        const active = (status?.house_mode || 'home') === opt.id;
                        const supportsDelay =
                          opt.id === 'away' || opt.id === 'night' || opt.id === 'vacation';
                        return (
                          <div
                            key={opt.id}
                            className={`rounded-xl border transition-colors ${
                              active
                                ? 'border-accent-border bg-accent-soft'
                                : 'border-transparent hover:bg-subtle'
                            }`}
                          >
                            <button
                              type="button"
                              onClick={() => {
                                setModeMenuOpen(false);
                                if (!active) handleModeChange(opt.id);
                              }}
                              className="flex min-h-[44px] sm:min-h-[40px] w-full items-center justify-between gap-2 px-2.5 py-2 text-left"
                            >
                              <div className="flex min-w-0 items-center gap-2.5">
                                <span
                                  className="h-2 w-2 shrink-0 rounded-full"
                                  style={{ backgroundColor: opt.dotColor }}
                                />
                                <ModeIcon
                                  className={`h-3.5 w-3.5 shrink-0 ${
                                    active ? 'text-accent-text' : 'text-muted'
                                  }`}
                                />
                                <div className="min-w-0">
                                  <div
                                    className={`text-xs font-semibold ${
                                      active ? 'text-accent-text' : 'text-ink'
                                    }`}
                                  >
                                    {opt.label}
                                  </div>
                                  <div className="truncate text-[10px] text-muted">{opt.desc}</div>
                                </div>
                              </div>
                              {active && (
                                <span className="shrink-0 rounded-full bg-surface px-2 py-0.5 text-[10px] font-semibold text-accent-text">
                                  Đang bật
                                </span>
                              )}
                            </button>
                            {supportsDelay && !active && (
                              <div className="flex items-center gap-1.5 px-2.5 pb-2 text-[10px] text-muted">
                                <span>Trễ rời nhà:</span>
                                {[30, 60].map((sec) => (
                                  <button
                                    key={sec}
                                    type="button"
                                    onClick={() => {
                                      setModeMenuOpen(false);
                                      handleModeChange(opt.id, { delaySeconds: sec });
                                    }}
                                    className="min-h-[28px] sm:min-h-0 rounded-md border border-line bg-surface px-2 py-0.5 font-medium text-ink hover:border-accent-border hover:text-accent-text"
                                  >
                                    {sec}s
                                  </button>
                                ))}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </DropdownMenu>
                </div>

                {/* Cluster 3: Unified LIVE + Camera Online Status Pill */}
                <button
                  type="button"
                  onClick={() => handleNavigate('cameras')}
                  className="pressable hidden sm:inline-flex min-h-[36px] shrink-0 items-center gap-2 rounded-[10px] border border-line bg-surface px-2.5 text-[11px] font-semibold tabular-nums text-ink shadow-[var(--shadow-sm)] hover:border-accent-border"
                  title={
                    sseConnected
                      ? `SSE Live • ${onlineCamCount}/${totalCamCount} camera hoạt động`
                      : 'Đang kết nối lại SSE...'
                  }
                >
                  <span className="inline-flex items-center gap-1.5">
                    <span
                      className={`h-2 w-2 shrink-0 rounded-full ${
                        sseConnected
                          ? 'anim-live-pulse bg-[var(--status-safe)]'
                          : 'bg-[var(--status-warn)]'
                      }`}
                    />
                    <span>{sseConnected ? 'LIVE' : 'OFF'}</span>
                  </span>
                  <span className="h-3 w-px bg-line" aria-hidden="true" />
                  <span className="inline-flex items-center gap-1 text-secondary">
                    <Video className="h-3.5 w-3.5 text-muted" strokeWidth={1.75} />
                    <span>
                      {onlineCamCount}/{totalCamCount}
                    </span>
                  </span>
                </button>

                {/* Cluster 4: Compact Hold SOS */}
                <HoldSosButton
                  compact
                  onTrigger={() => handleTriggerPanic('Topbar SOS')}
                  className="shrink-0"
                />
              </>
            )}

            {/* Cluster 5: Notification Center Bell */}
            <button
              type="button"
              onClick={() => setNotifDrawerOpen(true)}
              aria-label="Mở Trung tâm Thông báo"
              title="Trung tâm Thông báo"
              className="pressable relative flex h-10 w-10 sm:h-9 sm:w-9 shrink-0 items-center justify-center rounded-[10px] border border-line bg-surface text-ink shadow-[var(--shadow-sm)] hover:border-accent-border hover:bg-subtle"
            >
              <Bell className="h-4 w-4" strokeWidth={1.75} />
              {unreadNotifs > 0 && (
                <span className="pointer-events-none absolute -right-1 -top-1 z-20 flex min-w-[18px] items-center justify-center rounded-full bg-[var(--status-danger)] px-1 py-[1px] text-[10px] font-bold leading-tight text-white shadow-sm tabular-nums">
                  {unreadNotifs > 99 ? '99+' : unreadNotifs}
                </span>
              )}
            </button>

            {!isFamilyMode && (
              <button
                type="button"
                onClick={toggleQuickTheme}
                aria-label="Đổi giao diện Sáng / Tối"
                className="pressable hidden xl:flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] border border-line bg-surface text-muted shadow-[var(--shadow-sm)] hover:border-accent-border hover:bg-subtle hover:text-ink"
                title={
                  themePref === 'system'
                    ? `Đang theo hệ thống (${darkMode ? 'Tối' : 'Sáng'}) — Bấm để đổi`
                    : darkMode
                      ? 'Chuyển sang Light Mode'
                      : 'Chuyển sang Dark Mode'
                }
              >
                {darkMode ? (
                  <Sun className="h-4 w-4" strokeWidth={1.75} />
                ) : (
                  <Moon className="h-4 w-4" strokeWidth={1.75} />
                )}
              </button>
            )}

            {/* Cluster 6: Account Menu Popover */}
            <div className="relative shrink-0">
              <button
                ref={accountTriggerRef}
                type="button"
                onClick={() => setAccountMenuOpen((o) => !o)}
                aria-label="Tài khoản & Tiện ích"
                aria-expanded={accountMenuOpen}
                aria-haspopup="menu"
                className="pressable flex min-h-[40px] sm:min-h-[36px] items-center gap-2 rounded-[10px] border border-line bg-surface px-2 py-1 text-left shadow-[var(--shadow-sm)] hover:border-accent-border"
              >
                <span className="relative flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-accent text-[11px] font-semibold text-accent-fg">
                  {userInitial}
                  {!isFamilyMode && isAdmin && sudoUntil && (
                    <span
                      title="Sudo Mode đang mở"
                      className="absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full border-2 border-surface bg-[var(--status-warn)]"
                    />
                  )}
                </span>
                <span className="hidden lg:block max-w-[96px] truncate text-xs font-medium text-ink">
                  {authState.user?.username}
                </span>
                <ChevronDown className="hidden sm:block h-3.5 w-3.5 text-muted" />
              </button>

              <DropdownMenu
                open={accountMenuOpen}
                onClose={() => setAccountMenuOpen(false)}
                triggerRef={accountTriggerRef}
                widthClass="sm:w-64"
                ariaLabel="Menu tài khoản"
              >
                <div className="border-b border-line px-2 py-1.5">
                  <div className="truncate text-xs font-semibold text-ink">
                    {authState.user?.username}
                  </div>
                  <div className="text-[11px] text-muted uppercase">{authState.user?.role}</div>
                </div>

                <div className="px-1 py-1.5">
                  <div className="mb-1.5 px-1 text-[10px] font-semibold uppercase tracking-[0.06em] text-caption">
                    Giao diện
                  </div>
                  <SegmentedControl
                    options={THEME_OPTIONS}
                    value={themePref}
                    onChange={setThemePref}
                    accent
                  />
                </div>

                <div className="space-y-0.5 border-t border-line pt-1.5">
                  {isAdmin && (
                    <button
                      type="button"
                      onClick={handleToggleUiProfile}
                      className="flex min-h-[38px] w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-xs font-medium text-accent-text hover:bg-accent-soft"
                    >
                      <span className="flex items-center gap-2">
                        <Sliders className="h-3.5 w-3.5" />
                        <span>
                          {isFamilyMode ? 'Về Giao diện Quản trị' : 'Chế độ Gia đình (Đơn giản)'}
                        </span>
                      </span>
                    </button>
                  )}

                  {!isFamilyMode && (
                    <button
                      type="button"
                      onClick={cycleFontScale}
                      className="flex min-h-[38px] w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-xs text-ink hover:bg-subtle"
                    >
                      <span className="flex items-center gap-2">
                        <Type className="h-3.5 w-3.5 text-muted" />
                        <span>
                          Cỡ chữ: {fontScale === 'xlarge' ? 'Rất to' : fontScale === 'large' ? 'To' : 'Vừa'}
                        </span>
                      </span>
                    </button>
                  )}

                  {!isFamilyMode && isAdmin && (
                    <button
                      type="button"
                      onClick={() => {
                        setAccountMenuOpen(false);
                        if (!sudoUntil) requestSudo();
                      }}
                      className="flex min-h-[38px] w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-xs text-ink hover:bg-subtle"
                    >
                      <span className="flex items-center gap-2">
                        {sudoUntil ? (
                          <Unlock className="h-3.5 w-3.5 text-[var(--status-warn)]" />
                        ) : (
                          <Lock className="h-3.5 w-3.5 text-muted" />
                        )}
                        <span>{sudoUntil ? 'Sudo Mode đang mở' : 'Mở khóa Sudo (5p)'}</span>
                      </span>
                      {sudoUntil && (
                        <span className="rounded bg-[var(--status-warn-soft)] px-1.5 py-0.5 text-[10px] font-semibold tabular-nums text-[var(--status-warn)]">
                          {sudoRemainingLabel}
                        </span>
                      )}
                    </button>
                  )}

                  {!isFamilyMode && (
                    <>
                      <button
                        type="button"
                        onClick={() => {
                          setAccountMenuOpen(false);
                          setWallboardOpen(true);
                        }}
                        className="flex min-h-[38px] w-full items-center gap-2 rounded-lg px-2 py-1.5 text-xs text-ink hover:bg-subtle"
                      >
                        <Maximize2 className="h-3.5 w-3.5 text-muted" />
                        <span>Màn hình Wallboard TV</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          setAccountMenuOpen(false);
                          handleNavigate('system');
                        }}
                        className="flex min-h-[38px] w-full items-center gap-2 rounded-lg px-2 py-1.5 text-xs text-ink hover:bg-subtle"
                      >
                        <Settings className="h-3.5 w-3.5 text-muted" />
                        <span>Quản trị & Cài đặt</span>
                      </button>
                    </>
                  )}

                  <button
                    type="button"
                    onClick={handleLogout}
                    className="flex min-h-[38px] w-full items-center gap-2 rounded-lg px-2 py-1.5 text-xs font-medium text-[var(--status-danger)] hover:bg-[var(--status-danger-soft)]"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                    <span>Đăng xuất</span>
                  </button>
                </div>
              </DropdownMenu>
            </div>
          </div>
        </header>

        {/* SSE reconnect banner */}
        {sseBannerVisible && (
          <div className="no-print anim-slide-up flex items-center justify-center gap-2 border-b border-[var(--status-warn-border)] bg-[var(--status-warn-soft)] px-4 py-1.5 text-xs text-[var(--status-warn)]">
            <WifiOff className="h-3.5 w-3.5 shrink-0" />
            <span>Mất kết nối luồng real-time SSE — hệ thống đang tự động kết nối lại...</span>
          </div>
        )}

        {/* Exit Delay, Auto-Revert & Active Panic SOS strips */}
        {(() => {
          const pendDt = parseServerDate(status?.pending_mode_at);
          const pendSecs =
            status?.pending_house_mode && pendDt
              ? Math.max(0, Math.ceil((pendDt.getTime() - Date.now()) / 1000))
              : 0;
          const revMins = remainingMinutesFromUtc(status?.revert_at, Date.now());
          const panicDt = parseServerDate(status?.panic_active_until);
          const panicActive = panicDt && panicDt.getTime() > Date.now();
          return (
            <>
              {panicActive && (
                <div className="no-print anim-slide-up flex flex-wrap items-center justify-between gap-2.5 border-b border-[var(--status-danger-border)] bg-[var(--status-danger-soft)] px-3.5 sm:px-5 py-2.5 text-xs text-[var(--status-danger)]">
                  <div className="flex min-w-0 items-start sm:items-center gap-2 font-semibold">
                    <Siren className="mt-0.5 sm:mt-0 h-4 w-4 shrink-0" />
                    <span className="break-words">
                      KHẨN CẤP SOS ĐANG BẬT
                      {panicBanner?.triggered_by ? ` (${panicBanner.triggered_by})` : ''}
                      {panicBanner?.note ? ` — ${panicBanner.note}` : ''}
                    </span>
                  </div>
                  <div className="flex shrink-0 flex-wrap items-center gap-2">
                    {(panicBanner?.snapshot_urls || []).slice(0, 3).map((u, i) => (
                      <img
                        key={i}
                        src={u}
                        alt="SOS"
                        className="h-7 w-11 rounded border border-[var(--status-danger-border)] object-cover"
                      />
                    ))}
                    <button
                      type="button"
                      onClick={handleClearPanic}
                      className="pressable min-h-[40px] sm:min-h-[32px] shrink-0 rounded-lg bg-[#DC2626] px-3 py-1.5 text-xs sm:text-[11px] font-semibold text-white hover:bg-[#B91C1C]"
                    >
                      Tắt SOS (Đã an toàn)
                    </button>
                  </div>
                </div>
              )}

              {status?.pending_house_mode && pendSecs > 0 && (
                <div className="no-print anim-slide-up flex flex-wrap items-center justify-center gap-3 border-b border-[var(--status-warn-border)] bg-[var(--status-warn-soft)] px-3.5 sm:px-4 py-2 text-xs text-[var(--status-warn)]">
                  <svg className="h-5 w-5 -rotate-90 shrink-0" viewBox="0 0 24 24">
                    <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeOpacity="0.25" strokeWidth="2.5" />
                    <circle
                      cx="12"
                      cy="12"
                      r="9"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2.5"
                      strokeDasharray={56.5}
                      strokeDashoffset={56.5 * (1 - Math.min(1, pendSecs / 60))}
                    />
                  </svg>
                  <span className="tabular-nums font-medium">
                    Đếm ngược <strong>{pendSecs}s</strong> →{' '}
                    <strong>{status.pending_house_mode.toUpperCase()}</strong>
                  </span>
                  <button
                    type="button"
                    onClick={handleCancelPending}
                    className="pressable min-h-[36px] sm:min-h-0 rounded-lg border border-current px-3 py-1 text-xs sm:text-[11px] font-semibold hover:opacity-80"
                  >
                    Hủy
                  </button>
                </div>
              )}

              {revMins > 0 && status?.revert_to_mode && (
                <div className="no-print flex flex-wrap items-center justify-center gap-2 border-b border-line bg-subtle px-3.5 sm:px-4 py-1 text-[11px] text-muted tabular-nums text-center">
                  <span>
                    Chế độ tạm thời: tự hoàn nguyên về{' '}
                    <strong className="text-ink">{status.revert_to_mode.toUpperCase()}</strong> lúc{' '}
                    {formatTimeVN(status.revert_at)} (còn {revMins} phút)
                  </span>
                </div>
              )}
            </>
          );
        })()}

        <main className="w-full min-w-0 flex-1 md:min-h-0 md:overflow-y-auto overflow-x-hidden scroll-smooth px-4 py-4 sm:px-6 sm:py-6 lg:px-8">
          <div className={isFamilyMode ? 'mx-auto w-full max-w-5xl' : 'w-full'}>
          {activeTab !== 'overview' && (
            <h1 className="mb-4 sm:mb-5 text-xl sm:text-2xl font-semibold tracking-[-0.02em] text-ink">
              {visibleNavItems.find((n) => n.id === activeTab)?.label ||
                NAV_ITEMS.find((n) => n.id === activeTab)?.label}
            </h1>
          )}

          <ErrorBoundary
            resetKey={`${activeTab}:${uiProfile}`}
            onGoHome={() => handleNavigate('overview')}
          >
            <div key={activeTab} className="animate-fade-slide-up">
              {activeTab === 'overview' && (
              <CommandCenter
                user={authState.user}
                status={status}
                cameras={cameras}
                recentEvents={recentEvents}
                eventSummary={eventSummary}
                todayHourly={todayHourly}
                sseConnected={sseConnected}
                isAdmin={isAdmin}
                uiProfile={uiProfile}
                onRefresh={loadAll}
                onOpenWallboard={() => setWallboardOpen(true)}
                onSetModeWithOptions={handleModeChange}
                onTriggerPanic={handleTriggerPanic}
                onSystemMaintenance={async (minutes, note) => {
                  try {
                    const updated = await api.setSystemMaintenance(minutes, note);
                    setStatus(updated);
                    addToast(
                      'success',
                      minutes > 0 ? `Đã bật Bảo trì toàn nhà ${minutes} phút.` : 'Đã tắt Bảo trì toàn nhà.'
                    );
                  } catch (err) {
                    addToast('error', err.message);
                  }
                }}
                onQuickActionEvent={async (eventId, action) => {
                  const prev = recentEvents;
                  setRecentEvents((list) =>
                    list.map((e) => {
                      if (e.id !== eventId) return e;
                      if (action === 'star') return { ...e, is_starred: true };
                      if (action === 'unstar') return { ...e, is_starred: false };
                      if (action === 'false_positive') {
                        return { ...e, acknowledged: true, is_false_positive: true };
                      }
                      return { ...e, acknowledged: true };
                    })
                  );
                  try {
                    await api.bulkEvents([eventId], action);
                    const msgMap = {
                      false_positive: 'Đã đánh dấu báo nhầm.',
                      star: 'Đã lưu sự kiện quan trọng.',
                      unstar: 'Đã bỏ lưu sự kiện.',
                    };
                    addToast(
                      'success',
                      msgMap[action] || 'Đã xác nhận an toàn.',
                      action === 'false_positive'
                        ? {
                            actionLabel: 'Hoàn tác',
                            durationMs: 5000,
                            onAction: async () => {
                              await api.bulkEvents([eventId], 'clear_fp');
                              loadAll();
                            },
                          }
                        : {}
                    );
                    setEventRefreshToken((n) => n + 1);
                    await loadAll();
                  } catch (err) {
                    setRecentEvents(prev);
                    addToast('error', err.message);
                  }
                }}
                onSnoozeCamera={async (camId, mins) => {
                  await api.snoozeCamera(camId, mins);
                  await loadAll();
                }}
                onOpenRoi={(cam) => setRoiModalCam(cam)}
                onToggleFall={async (cam) => {
                  await api.updateCamera(cam.id, {
                    fall_detection_enabled: !cam.fall_detection_enabled,
                  });
                  await loadAll();
                }}
                onNavigate={handleNavigate}
              />
            )}

            <Suspense
              fallback={
                <div className="space-y-4">
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                    <Skeleton className="h-24 w-full" />
                    <Skeleton className="h-24 w-full" />
                    <Skeleton className="h-24 w-full" />
                  </div>
                  <Skeleton className="h-64 w-full" />
                </div>
              }
            >
              {activeTab === 'timeline' && (
                <EventTimeline
                  cameras={cameras}
                  refreshToken={eventRefreshToken}
                  timelineNav={timelineNav}
                  eventSummary={eventSummary}
                  isAdmin={isAdmin}
                  uiProfile={uiProfile}
                  onOpenCleanup={
                    isAdmin
                      ? () => handleNavigate('system', { subTab: 'cleanup' })
                      : undefined
                  }
                  onToast={addToast}
                  onDataMutated={loadAll}
                />
              )}

              {activeTab === 'analytics' && <AnalyticsView />}

              {activeTab === 'assistant' && (
                <AssistantChat
                  cameras={cameras}
                  uiProfile={uiProfile}
                  telegramHidden={status?.telegram_ui_hidden ?? true}
                  onModeConfirmed={loadAll}
                  onNavigate={handleNavigate}
                  onToast={addToast}
                />
              )}

              {activeTab === 'cameras' && (
                <CameraManager
                  cameras={cameras}
                  onRefresh={loadAll}
                  isAdmin={isAdmin}
                  onToast={addToast}
                  onRequestSudo={requestSudo}
                  lastConnectionEvent={lastConnectionEvent}
                  onOpenSimulator={(camId) => {
                    setSimulatorCameraId(camId || '');
                    handleNavigate('simulator');
                  }}
                />
              )}

              {activeTab === 'faces' && (
                <FaceManager
                  status={status}
                  onStatusRefresh={loadAll}
                  isAdmin={isAdmin}
                  onToast={addToast}
                />
              )}

              {activeTab === 'schedules' && (
                <ScheduleManager
                  status={status}
                  onStatusRefresh={loadAll}
                  isAdmin={isAdmin}
                  onToast={addToast}
                />
              )}

              {activeTab === 'system' && (
                <AdminSystemView
                  currentUser={authState.user}
                  status={status}
                  cameras={cameras}
                  initialSubTab={adminSubTab}
                  initialSimulatorCameraId={simulatorCameraId}
                  onEventCreated={() => {
                    setEventRefreshToken((n) => n + 1);
                    loadAll();
                  }}
                  onStatusRefresh={loadAll}
                  onUserRefresh={checkAuth}
                  onToast={addToast}
                  themePref={themePref}
                  onChangeThemePref={setThemePref}
                  uiProfile={uiProfile}
                  onChangeUiProfile={setUiProfile}
                  fontScale={fontScale}
                  onToggleFontScale={toggleFontScale}
                  onChangeFontScale={setFontScale}
                />
              )}
            </Suspense>
            </div>
          </ErrorBoundary>
          </div>
        </main>
      </div>

      {/* Mobile Bottom Navigation (>= 44px touch targets; 3 big tabs >= 56px for `family`, 5 tabs for `admin`) */}
      <nav className="glass-chrome pb-safe fixed inset-x-0 bottom-0 z-30 flex items-center justify-around border-t border-line pt-1.5 md:hidden">
        {mobileNavList.map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => handleNavigate(item.id)}
              className={`pressable relative flex min-w-0 flex-1 flex-col items-center justify-center rounded-xl px-1 ${
                isFamilyMode ? 'min-h-[56px] gap-1 py-1.5 text-xs' : 'min-h-[44px] gap-0.5 py-1 text-[10px]'
              }`}
            >
              <span
                className={`flex items-center justify-center rounded-full transition-colors ${
                  isFamilyMode ? 'h-7 w-12' : 'h-6 w-10'
                } ${active ? 'bg-accent-soft text-accent-text' : 'text-muted'}`}
              >
                <Icon
                  className={isFamilyMode ? 'h-5 w-5' : 'h-4 w-4'}
                  strokeWidth={active ? 2.15 : 1.75}
                />
              </span>
              <span
                className={`whitespace-nowrap ${
                  active ? 'font-semibold text-accent-text' : 'text-muted'
                }`}
              >
                {item.mobileLabel || item.label}
              </span>
            </button>
          );
        })}
        {!isFamilyMode && (
          <button
            type="button"
            onClick={() => setMobileMenuOpen(true)}
            className="pressable flex min-h-[44px] min-w-0 flex-1 flex-col items-center justify-center gap-0.5 rounded-xl px-1 py-1 text-[10px]"
          >
            <span
              className={`flex h-6 w-10 items-center justify-center rounded-full transition-colors ${
                secondaryActive ? 'bg-accent-soft text-accent-text' : 'text-muted'
              }`}
            >
              <LayoutGrid className="h-4 w-4" />
            </span>
            <span
              className={`whitespace-nowrap ${
                secondaryActive ? 'font-semibold text-accent-text' : 'text-muted'
              }`}
            >
              Thêm
            </span>
          </button>
        )}
      </nav>

      {/* Mobile Drawer for Secondary Modules */}
      {mobileMenuOpen && (
        <Modal
          title="Menu & Công cụ"
          subtitle={`${authState.user?.username} (${authState.user?.role})`}
          onClose={() => setMobileMenuOpen(false)}
          maxWidth="max-w-md"
        >
          <button
            type="button"
            onClick={() => {
              setMobileMenuOpen(false);
              setPaletteOpen(true);
            }}
            className="flex min-h-[44px] w-full items-center gap-2.5 rounded-xl border border-line bg-subtle px-3.5 text-xs text-muted hover:border-strong hover:text-ink"
          >
            <Search className="h-4 w-4 shrink-0" />
            <span>Tìm nhanh trang, camera, đổi chế độ...</span>
          </button>

          <div className="grid grid-cols-2 gap-2">
            {NAV_ITEMS.filter((i) => !MOBILE_PRIMARY_NAV.some((p) => p.id === i.id)).map((item) => {
              const Icon = item.icon;
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleNavigate(item.id)}
                  className={`pressable flex min-h-[46px] items-center gap-2.5 rounded-xl border px-3 py-2 text-left text-xs font-medium ${
                    active
                      ? 'border-accent-border bg-accent-soft font-semibold text-accent-text'
                      : 'border-line bg-surface text-ink hover:bg-subtle'
                  }`}
                >
                  <Icon
                    className={`h-4 w-4 shrink-0 ${active ? 'text-accent-text' : 'text-muted'}`}
                  />
                  <span className="truncate">{item.label}</span>
                </button>
              );
            })}
          </div>

          <div className="grid grid-cols-2 gap-2 border-t border-line pt-3">
            <button
              type="button"
              onClick={() => {
                setMobileMenuOpen(false);
                setNotifDrawerOpen(true);
              }}
              className="flex min-h-[44px] items-center justify-center gap-1.5 rounded-[10px] border border-strong bg-surface px-3 text-xs font-medium text-ink"
            >
              <Bell className="h-4 w-4 shrink-0" />
              <span>Thông báo {unreadNotifs > 0 ? `(${unreadNotifs})` : ''}</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setMobileMenuOpen(false);
                setWallboardOpen(true);
              }}
              className="flex min-h-[44px] items-center justify-center gap-1.5 rounded-[10px] border border-strong bg-surface px-3 text-xs font-medium text-ink"
            >
              <Maximize2 className="h-4 w-4 shrink-0" />
              <span>Wallboard</span>
            </button>
            {isAdmin && !sudoUntil && (
              <button
                type="button"
                onClick={() => {
                  setMobileMenuOpen(false);
                  requestSudo();
                }}
                className="col-span-2 flex min-h-[44px] items-center justify-center gap-1.5 rounded-[10px] border border-strong bg-surface px-3 text-xs font-medium text-ink"
              >
                <Lock className="h-4 w-4 shrink-0" />
                <span>Mở khóa Sudo Mode (5 phút)</span>
              </button>
            )}
          </div>
        </Modal>
      )}

      <Suspense fallback={null}>
        {roiModalCam && (
          <RoiEditorModal
            camera={roiModalCam}
            onClose={() => setRoiModalCam(null)}
            onSaved={loadAll}
          />
        )}

        {wallboardOpen && (
          <WallboardModal
            open={wallboardOpen}
            onClose={() => setWallboardOpen(false)}
            status={status}
            cameras={cameras}
            recentEvents={recentEvents}
            sseConnected={sseConnected}
            onTriggerPanic={handleTriggerPanic}
            onClearPanic={handleClearPanic}
          />
        )}

        <NotificationDrawer
          open={notifDrawerOpen}
          onClose={() => setNotifDrawerOpen(false)}
          isAdmin={isAdmin}
          unreadCount={unreadNotifs}
          onUnreadChange={setUnreadNotifs}
          onNavigateDeepLink={(deepLink, eventId) => applyDeepLink(deepLink, eventId)}
          onToast={addToast}
          refreshToken={notifRefreshToken}
        />
      </Suspense>

      <SudoModal
        open={sudoOpen}
        totpEnabled={Boolean(authState.user?.totp_enabled)}
        onClose={() => finishSudo(false)}
        onUnlocked={() => finishSudo(true)}
      />

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        navItems={visibleNavItems}
        cameras={cameras}
        onSelectTab={handleNavigate}
        onSetMode={handleModeChange}
      />

      <ToastContainer
        toasts={toasts}
        onDismiss={(id) => setToasts((p) => p.filter((t) => t.id !== id))}
      />
    </div>
  );
}
