import React, { useState, useEffect, useCallback, useRef, lazy, Suspense } from 'react';
import {
  LayoutDashboard,
  History,
  BarChart3,
  Camera,
  Users,
  CalendarClock,
  MessageSquareText,
  FlaskConical,
  ShieldCheck,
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
  Volume2,
  VolumeX,
  Lock,
  Unlock,
} from 'lucide-react';
import { api, setUnauthorizedHandler, setSudoRequiredHandler } from './api/client';
import { parseServerDate } from './utils/datetime';
import LoginScreen from './components/LoginScreen';
import CommandCenter from './components/CommandCenter';
import SudoModal from './components/SudoModal';
import CommandPalette from './components/CommandPalette';
import ToastContainer from './components/ui/Toast';
import Skeleton from './components/ui/Skeleton';

// Route-level Code Splitting for secondary & heavy views
const AnalyticsView = lazy(() => import('./components/AnalyticsView'));
const EventTimeline = lazy(() => import('./components/EventTimeline'));
const CameraManager = lazy(() => import('./components/CameraManager'));
const FaceManager = lazy(() => import('./components/FaceManager'));
const ScheduleManager = lazy(() => import('./components/ScheduleManager'));
const AssistantChat = lazy(() => import('./components/AssistantChat'));
const TestSimulator = lazy(() => import('./components/TestSimulator'));
const AdminSystemView = lazy(() => import('./components/AdminSystemView'));
const RoiEditorModal = lazy(() => import('./components/RoiEditorModal'));
const WallboardModal = lazy(() => import('./components/WallboardModal'));

const NAV_ITEMS = [
  { id: 'overview', label: 'Tổng quan', icon: LayoutDashboard },
  { id: 'timeline', label: 'Sự kiện', icon: History },
  { id: 'analytics', label: 'Phân tích', icon: BarChart3 },
  { id: 'assistant', label: 'Quản gia AI', icon: MessageSquareText },
  { id: 'cameras', label: 'Camera & ROI', icon: Camera },
  { id: 'faces', label: 'Khuôn mặt', icon: Users },
  { id: 'schedules', label: 'Lịch & Vision', icon: CalendarClock },
  { id: 'simulator', label: 'Simulator', icon: FlaskConical },
  { id: 'system', label: 'Hệ thống', icon: Settings },
];

const MOBILE_NAV = NAV_ITEMS.slice(0, 4);

const MODE_OPTIONS = [
  { id: 'home', label: 'Ở nhà', icon: Home, active: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40' },
  { id: 'away', label: 'Vắng nhà', icon: Plane, active: 'bg-rose-500/15 text-rose-300 border-rose-500/40' },
  { id: 'night', label: 'Ngủ đêm', icon: MoonStar, active: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/40' },
];

function playAlertBeep() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.value = 880;
    gain.gain.value = 0.08;
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.16);
  } catch {
    // Ignore autoplay errors
  }
}

export default function App() {
  const [authState, setAuthState] = useState({
    loading: true,
    needsSetup: false,
    authenticated: false,
    user: null,
  });

  const [activeTab, setActiveTab] = useState('overview');
  const [timelineCameraFilter, setTimelineCameraFilter] = useState('');
  const [timelineHourFilter, setTimelineHourFilter] = useState(null);
  const [todayHourly, setTodayHourly] = useState([]);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [darkMode, setDarkMode] = useState(true);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [soundEnabled, setSoundEnabled] = useState(false);
  const soundEnabledRef = useRef(false);
  soundEnabledRef.current = soundEnabled;

  const [status, setStatus] = useState(null);
  const [cameras, setCameras] = useState([]);
  const [recentEvents, setRecentEvents] = useState([]);
  const [updatingMode, setUpdatingMode] = useState(false);
  const [eventRefreshToken, setEventRefreshToken] = useState(0);
  const [sseConnected, setSseConnected] = useState(false);
  const [roiModalCam, setRoiModalCam] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [wallboardOpen, setWallboardOpen] = useState(false);
  const [sudoOpen, setSudoOpen] = useState(false);
  const [sudoUntil, setSudoUntil] = useState(null);
  const [, setClockTick] = useState(0);
  const sudoResolverRef = useRef(null);

  const requestSudo = useCallback(
    () =>
      new Promise((resolve) => {
        // Resolve any pending prompt as cancelled before opening a new one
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

  // 1s tick only while Sudo countdown is visible
  useEffect(() => {
    if (!sudoUntil) return undefined;
    const t = setInterval(() => {
      if (Date.now() > sudoUntil) setSudoUntil(null);
      setClockTick((n) => n + 1);
    }, 1000);
    return () => clearInterval(t);
  }, [sudoUntil]);

  const addToast = useCallback((type, message, opts = {}) => {
    const id = Date.now() + Math.random();
    const duration = opts.durationMs || 4500;
    setToasts((prev) => [
      ...prev.slice(-3),
      {
        id,
        type,
        message,
        actionLabel: opts.actionLabel || '',
        onAction: opts.onAction || null,
      },
    ]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, duration);
  }, []);

  // Theme sync
  useEffect(() => {
    const root = document.documentElement;
    if (darkMode) root.classList.add('dark');
    else root.classList.remove('dark');
  }, [darkMode]);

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

  // Auth bootstrap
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
      const [sys, cams, evs, ana] = await Promise.all([
        api.getStatus(),
        api.listCameras(),
        api.listEvents({ limit: 20 }),
        api.getAnalytics(1).catch(() => null),
      ]);
      setStatus(sys);
      setCameras(cams);
      setRecentEvents(evs.items || []);
      if (ana?.today_hourly) setTodayHourly(ana.today_hourly);
    } catch (err) {
      addToast('error', err.message);
    }
  }, [authState.authenticated, addToast]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  // Real-time SSE subscription with smooth reconnect
  useEffect(() => {
    if (!authState.authenticated) return undefined;
    let es = null;
    let closed = false;
    let retryTimer = null;

    const connect = () => {
      if (closed) return;
      es = new EventSource('/api/stream/events', { withCredentials: true });
      es.onopen = () => setSseConnected(true);
      es.addEventListener('connected', () => setSseConnected(true));
      es.addEventListener('new_event', (e) => {
        try {
          const payload = JSON.parse(e.data);
          const lbl = payload.fall_detected ? 'TÉ NGÃ' : payload.alert_level;
          addToast(
            payload.alert_level === 'RED' ? 'error' : 'info',
            `[${lbl}] ${payload.camera_name}: ${payload.person_count} người`
          );
          if (soundEnabledRef.current && payload.alert_level !== 'GREEN') {
            playAlertBeep();
          }
        } catch {
          // ignore
        }
        setEventRefreshToken((n) => n + 1);
        loadAll();
      });
      es.addEventListener('mode_changed', () => loadAll());
      es.addEventListener('camera_updated', () => loadAll());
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
      es?.close();
      setSseConnected(false);
    };
  }, [authState.authenticated, addToast, loadAll]);

  const handleModeChange = async (mode) => {
    const prevStatus = status;
    setUpdatingMode(true);
    setStatus((s) => (s ? { ...s, house_mode: mode } : s));
    try {
      const updated = await api.setHouseMode(mode);
      setStatus(updated);
      addToast('success', `Đã chuyển chế độ nhà sang ${mode.toUpperCase()}`);
    } catch (err) {
      setStatus(prevStatus);
      addToast('error', err.message);
    } finally {
      setUpdatingMode(false);
    }
  };

  const handleNavigate = (tabId, opts = {}) => {
    if (opts.cameraId !== undefined) setTimelineCameraFilter(opts.cameraId);
    else if (tabId !== 'timeline') setTimelineCameraFilter('');
    if (opts.hour !== undefined) setTimelineHourFilter(opts.hour);
    else if (tabId !== 'timeline') setTimelineHourFilter(null);
    setActiveTab(tabId);
  };

  const handleLogout = async () => {
    await api.logout();
    setAuthState((prev) => ({ ...prev, authenticated: false, user: null }));
  };

  if (authState.loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas text-sm text-muted">
        Đang khởi tạo HomeGuard AI...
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

  return (
    <div className="flex min-h-screen bg-canvas text-ink">
      {/* Desktop Collapsible Sidebar */}
      <aside
        className={`hidden md:flex flex-col border-r border-line bg-elevated/80 backdrop-blur transition-all ${
          sidebarCollapsed ? 'w-16' : 'w-60'
        }`}
      >
        <div className="flex h-14 items-center justify-between border-b border-line px-3.5">
          {!sidebarCollapsed && (
            <div className="flex items-center gap-2">
              <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-indigo-600/20 text-indigo-400">
                <ShieldCheck className="h-5 w-5" />
              </div>
              <span className="text-sm font-bold tracking-tight">HomeGuard AI</span>
            </div>
          )}
          <button
            type="button"
            onClick={() => setSidebarCollapsed((v) => !v)}
            className="rounded-lg p-1.5 text-muted hover:text-ink"
          >
            {sidebarCollapsed ? (
              <PanelLeftOpen className="h-4 w-4" />
            ) : (
              <PanelLeftClose className="h-4 w-4" />
            )}
          </button>
        </div>

        <nav className="flex-1 space-y-1 p-2">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleNavigate(item.id)}
                title={item.label}
                className={`flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium transition ${
                  active
                    ? 'bg-indigo-600 text-white shadow-sm'
                    : 'text-muted hover:bg-slate-800/15 hover:text-ink'
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                {!sidebarCollapsed && <span>{item.label}</span>}
              </button>
            );
          })}
        </nav>

        <div className="border-t border-line p-2.5 space-y-2 text-xs">
          {!sidebarCollapsed && (
            <div className="px-2 text-[11px] text-muted truncate">
              {authState.user?.username} ({authState.user?.role})
            </div>
          )}
          <button
            type="button"
            onClick={handleLogout}
            className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-xs text-rose-400 hover:bg-rose-500/10"
          >
            <LogOut className="h-4 w-4 shrink-0" />
            {!sidebarCollapsed && <span>Đăng xuất</span>}
          </button>
        </div>
      </aside>

      {/* Main Content Column */}
      <div className="flex min-w-0 flex-1 flex-col pb-20 md:pb-6">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-2 border-b border-line bg-surface px-3 backdrop-blur sm:px-4">
          <div className="flex min-w-0 items-center gap-2">
            {/* House mode pills (2-second glance) */}
            <div className="flex items-center rounded-xl border border-line bg-elevated p-0.5">
              {MODE_OPTIONS.map((m) => {
                const Icon = m.icon;
                const active = status?.house_mode === m.id;
                return (
                  <button
                    key={m.id}
                    type="button"
                    disabled={updatingMode || active}
                    onClick={() => handleModeChange(m.id)}
                    title={m.label}
                    className={`flex items-center gap-1.5 rounded-lg border px-2 py-1 text-[11px] font-semibold transition ${
                      active ? m.active : 'border-transparent text-muted hover:text-ink'
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    <span className={active ? 'inline' : 'hidden lg:inline'}>{m.label}</span>
                  </button>
                );
              })}
            </div>

            {/* Cameras online */}
            <button
              type="button"
              onClick={() => handleNavigate('cameras')}
              className={`hidden sm:inline-flex items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-[11px] font-semibold tabular-nums ${
                (status?.offline_cameras || 0) > 0
                  ? 'border-rose-500/40 bg-rose-500/10 text-rose-300'
                  : 'border-line bg-elevated text-ink'
              }`}
              title="Camera đang online / tổng số camera bật"
            >
              <Video className="h-3.5 w-3.5" />
              <span>
                {Math.max(0, (status?.active_cameras || 0) - (status?.offline_cameras || 0))}/
                {status?.active_cameras || 0}
              </span>
            </button>

            {/* LIVE SSE */}
            <span
              className={`inline-flex items-center gap-1.5 rounded-xl border px-2 py-1.5 text-[11px] font-bold tracking-wide ${
                sseConnected
                  ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                  : 'border-line bg-elevated text-muted'
              }`}
              title={sseConnected ? 'Real-time SSE đang kết nối' : 'Đang kết nối lại...'}
            >
              <span className="relative flex h-2 w-2">
                {sseConnected && (
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-60 motion-reduce:animate-none" />
                )}
                <span className={`relative inline-flex h-2 w-2 rounded-full ${sseConnected ? 'bg-emerald-400' : 'bg-slate-500'}`} />
              </span>
              <span className="hidden sm:inline">{sseConnected ? 'LIVE' : 'OFF'}</span>
            </span>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              className="hidden md:inline-flex items-center gap-2 rounded-xl border border-line bg-elevated px-3 py-1.5 text-xs text-muted hover:text-ink"
            >
              <Search className="h-3.5 w-3.5" />
              <span>Tìm nhanh</span>
              <kbd className="rounded bg-slate-800/30 px-1.5 py-0.5 text-[10px]">Ctrl+K</kbd>
            </button>

            <button
              type="button"
              onClick={() => setWallboardOpen(true)}
              className="rounded-xl border border-line bg-elevated p-2 text-muted hover:text-ink"
              title="Màn hình giám sát (Wallboard)"
            >
              <Maximize2 className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={() => setSoundEnabled((s) => !s)}
              className={`hidden sm:inline-flex rounded-xl border border-line bg-elevated p-2 ${
                soundEnabled ? 'text-amber-300' : 'text-muted hover:text-ink'
              }`}
              title={soundEnabled ? 'Tắt chuông cảnh báo' : 'Bật chuông cảnh báo'}
            >
              {soundEnabled ? <Volume2 className="h-4 w-4" /> : <VolumeX className="h-4 w-4" />}
            </button>

            {isAdmin && (
              <button
                type="button"
                onClick={() => (sudoUntil ? null : requestSudo())}
                className={`hidden sm:inline-flex items-center gap-1 rounded-xl border px-2 py-1.5 text-[11px] font-semibold tabular-nums ${
                  sudoUntil
                    ? 'border-amber-500/40 bg-amber-500/10 text-amber-300'
                    : 'border-line bg-elevated text-muted hover:text-ink'
                }`}
                title={sudoUntil ? 'Sudo Mode đang mở' : 'Mở Sudo Mode (5 phút)'}
              >
                {sudoUntil ? <Unlock className="h-3.5 w-3.5" /> : <Lock className="h-3.5 w-3.5" />}
                {sudoUntil && (
                  <span>
                    {(() => {
                      const s = Math.max(0, Math.round((sudoUntil - Date.now()) / 1000));
                      return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
                    })()}
                  </span>
                )}
              </button>
            )}

            <button
              type="button"
              onClick={() => setDarkMode((d) => !d)}
              className="rounded-xl border border-line bg-elevated p-2 text-muted hover:text-ink"
              title="Đổi giao diện Sáng / Tối"
            >
              {darkMode ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>

            <button
              type="button"
              onClick={handleLogout}
              className="md:hidden rounded-xl border border-line bg-elevated p-2 text-rose-400"
              title="Đăng xuất"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6">
          <h1 className="mb-4 text-lg font-semibold tracking-tight text-ink">
            {NAV_ITEMS.find((n) => n.id === activeTab)?.label}
          </h1>
          {activeTab === 'overview' && (
            <CommandCenter
              status={status}
              cameras={cameras}
              recentEvents={recentEvents}
              todayHourly={todayHourly}
              sseConnected={sseConnected}
              isAdmin={isAdmin}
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
                  list.map((e) =>
                    e.id === eventId
                      ? {
                          ...e,
                          acknowledged: true,
                          is_false_positive: action === 'false_positive' ? true : e.is_false_positive,
                        }
                      : e
                  )
                );
                try {
                  await api.bulkEvents([eventId], action);
                  addToast(
                    'success',
                    action === 'false_positive' ? 'Đã đánh dấu báo nhầm.' : 'Đã xác nhận an toàn.',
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

          <Suspense fallback={<Skeleton className="h-64 w-full" />}>
            {activeTab === 'timeline' && (
              <EventTimeline
                cameras={cameras}
                refreshToken={eventRefreshToken}
                initialCameraId={timelineCameraFilter}
                initialHour={timelineHourFilter}
                isAdmin={isAdmin}
                onToast={addToast}
                onDataMutated={loadAll}
              />
            )}

            {activeTab === 'analytics' && <AnalyticsView />}

            {activeTab === 'assistant' && (
              <AssistantChat cameras={cameras} onModeConfirmed={loadAll} />
            )}

            {activeTab === 'cameras' && (
              <CameraManager
                cameras={cameras}
                onRefresh={loadAll}
                isAdmin={isAdmin}
                onToast={addToast}
                onRequestSudo={requestSudo}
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

            {activeTab === 'simulator' && (
              <TestSimulator
                cameras={cameras}
                onEventCreated={() => {
                  setEventRefreshToken((n) => n + 1);
                  loadAll();
                }}
              />
            )}

            {activeTab === 'system' && (
              <AdminSystemView
                currentUser={authState.user}
                status={status}
                onStatusRefresh={loadAll}
                onUserRefresh={checkAuth}
                onToast={addToast}
              />
            )}
          </Suspense>
        </main>
      </div>

      {/* Mobile Bottom Navigation */}
      <nav className="fixed bottom-0 inset-x-0 z-30 flex items-center justify-around border-t border-line bg-elevated/95 py-1.5 backdrop-blur md:hidden">
        {MOBILE_NAV.map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => handleNavigate(item.id)}
              className={`flex flex-col items-center gap-0.5 px-2 py-1 text-[10px] ${
                active ? 'text-indigo-400 font-semibold' : 'text-muted'
              }`}
            >
              <Icon className="h-4 w-4" />
              <span>{item.label}</span>
            </button>
          );
        })}
        <button
          type="button"
          onClick={() => handleNavigate('system')}
          className={`flex flex-col items-center gap-0.5 px-2 py-1 text-[10px] ${
            activeTab === 'system' ? 'text-indigo-400 font-semibold' : 'text-muted'
          }`}
        >
          <Settings className="h-4 w-4" />
          <span>Hệ thống</span>
        </button>
      </nav>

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
          />
        )}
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
        navItems={NAV_ITEMS}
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
