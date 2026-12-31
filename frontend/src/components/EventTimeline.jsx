import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import {
  RefreshCw,
  X,
  CheckCircle2,
  Star,
  AlertOctagon,
  Download,
  Trash2,
  UserPlus,
  SlidersHorizontal,
  Ban,
  ChevronDown,
  Search,
  RotateCcw,
  Printer,
  Filter,
  Sparkles,
  VideoOff,
  MoreHorizontal,
  ZoomIn,
} from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import { Input, Select } from './ui/Input';
import DropdownMenu from './ui/DropdownMenu';
import Modal from './ui/Modal';
import { EventCardSkeleton } from './ui/Skeleton';
import EmptyState from './ui/EmptyState';
import ConfirmDialog from './ui/ConfirmDialog';
import ImageLightbox from './ui/ImageLightbox';
import FamilyEventCard from './ui/FamilyEventCard';
import SegmentedControl from './ui/SegmentedControl';
import {
  formatDateTimeVN,
  formatTimeVN,
  getDateGroupLabelVN,
} from '../utils/datetime';
import { formatFriendlyEvent, getAlertLabel, getUiProfileConfig } from '../data/uiLabels';

const VIEW_TABS = [
  { id: 'list', label: 'Danh sách đơn' },
  { id: 'incidents', label: 'Theo sự cố (Đa cam)' },
];

const LEVEL_TONE = { GREEN: 'green', YELLOW: 'yellow', RED: 'red' };
const FILTER_STORAGE_KEY = 'hg_timeline_filters_v6';

export default function EventTimeline({
  cameras = [],
  refreshToken,
  timelineNav = null,
  eventSummary = null,
  initialCameraId = '',
  initialHour = null,
  initialEventId = null,
  isAdmin = true,
  uiProfile = 'admin',
  onOpenCleanup,
  onToast,
  onDataMutated,
}) {
  const savedFilters = useMemo(() => {
    try {
      return JSON.parse(localStorage.getItem(FILTER_STORAGE_KEY) || '{}');
    } catch {
      return {};
    }
  }, []);

  const [events, setEvents] = useState([]);
  const [total, setTotal] = useState(0);
  const [nextCursor, setNextCursor] = useState(null);
  const [hasMore, setHasMore] = useState(false);

  const [cameraId, setCameraId] = useState(() => {
    if (timelineNav?.resetFilters) return timelineNav.cameraId || '';
    const cand = timelineNav?.cameraId || initialCameraId || savedFilters.cameraId || '';
    if (cand && cameras.length > 0 && !cameras.some((c) => c.id === cand)) return '';
    return cand;
  });
  const [alertLevel, setAlertLevel] = useState(() =>
    timelineNav?.resetFilters ? timelineNav.alertLevel || '' : savedFilters.alertLevel || ''
  );
  const [startDate, setStartDate] = useState(() =>
    timelineNav?.resetFilters ? timelineNav.date || '' : ''
  );
  const [endDate, setEndDate] = useState(() =>
    timelineNav?.resetFilters ? timelineNav.date || '' : ''
  );
  const [hourFilter, setHourFilter] = useState(() =>
    timelineNav?.resetFilters ? (timelineNav.hour ?? null) : (timelineNav?.hour ?? initialHour)
  );
  const [hourStartFilter, setHourStartFilter] = useState(() =>
    timelineNav?.resetFilters ? (timelineNav.hourStart ?? null) : null
  );
  const [hourEndFilter, setHourEndFilter] = useState(() =>
    timelineNav?.resetFilters ? (timelineNav.hourEnd ?? null) : null
  );
  const [quickFilter, setQuickFilter] = useState(() =>
    timelineNav?.resetFilters ? timelineNav.quickFilter || '' : savedFilters.quickFilter || ''
  );
  const [searchInput, setSearchInput] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');

  const [selectedIds, setSelectedIds] = useState([]);
  const [viewMode, setViewMode] = useState('list');
  const [incidents, setIncidents] = useState([]);
  const [loadingIncidents, setLoadingIncidents] = useState(false);
  const [expandedIncidentIds, setExpandedIncidentIds] = useState({});
  const [expandedTechIds, setExpandedTechIds] = useState({});
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);

  const [lightboxIdx, setLightboxIdx] = useState(-1);
  const [burstIdx, setBurstIdx] = useState(0);
  const [filterSheetOpen, setFilterSheetOpen] = useState(false);
  const [desktopFilterOpen, setDesktopFilterOpen] = useState(false);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const [openCardMenuId, setOpenCardMenuId] = useState(null);
  const [confirmPermanentBulk, setConfirmPermanentBulk] = useState(false);
  const [brokenImgIds, setBrokenImgIds] = useState({});
  const [familyTab, setFamilyTab] = useState('all');
  const [familyCameraId, setFamilyCameraId] = useState(() => {
    if (uiProfile !== 'family') return '';
    const cand = timelineNav?.cameraId || initialCameraId || '';
    if (cand && cameras.length > 0 && !cameras.some((c) => c.id === cand)) return '';
    return cand;
  });
  const [loadError, setLoadError] = useState('');
  const [localSummary, setLocalSummary] = useState(eventSummary);
  const filterBtnRef = useRef(null);
  const exportBtnRef = useRef(null);

  // Active Learning Face Enrollment Modal
  const [enrollEvent, setEnrollEvent] = useState(null);
  const [knownFaces, setKnownFaces] = useState([]);
  const [enrollFaceId, setEnrollFaceId] = useState('');
  const [enrollNewName, setEnrollNewName] = useState('');
  const [enrollTrust, setEnrollTrust] = useState('GREEN');
  const [enrolling, setEnrolling] = useState(false);

  const abortRef = useRef(null);
  const lastFetchedKeyRef = useRef('');
  const lastNavNonceRef = useRef(timelineNav?.nonce ?? null);

  useEffect(() => {
    if (eventSummary) setLocalSummary(eventSummary);
  }, [eventSummary]);

  // Prune any stale camera_id (e.g. deleted camera left in localStorage) immediately
  useEffect(() => {
    if (!cameras.length) return;
    if (cameraId && !cameras.some((c) => c.id === cameraId)) {
      setCameraId('');
    }
    if (familyCameraId && !cameras.some((c) => c.id === familyCameraId)) {
      setFamilyCameraId('');
    }
  }, [cameras, cameraId, familyCameraId]);

  useEffect(() => {
    if (!timelineNav?.nonce || timelineNav.nonce === lastNavNonceRef.current) return;
    lastNavNonceRef.current = timelineNav.nonce;
    if (timelineNav.resetFilters) {
      setCameraId(timelineNav.cameraId || '');
      setFamilyCameraId(timelineNav.cameraId || '');
      setAlertLevel(timelineNav.alertLevel || '');
      setStartDate(timelineNav.date || '');
      setEndDate(timelineNav.date || '');
      setHourFilter(timelineNav.hour ?? null);
      setHourStartFilter(timelineNav.hourStart ?? null);
      setHourEndFilter(timelineNav.hourEnd ?? null);
      setQuickFilter(timelineNav.quickFilter || '');
      setSearchInput('');
      setDebouncedQuery('');
      setFamilyTab(timelineNav.quickFilter === 'unack' ? 'need_review' : 'all');
    } else {
      if (timelineNav.cameraId) {
        setCameraId(timelineNav.cameraId);
        setFamilyCameraId(timelineNav.cameraId);
      }
      if (timelineNav.hour !== undefined && timelineNav.hour !== null) {
        setHourFilter(timelineNav.hour);
      }
    }
  }, [timelineNav]);

  const targetEventId = timelineNav?.eventId ?? initialEventId;
  useEffect(() => {
    if (!targetEventId || !events.length) return;
    const matchIdx = events.findIndex((e) => Number(e.id) === Number(targetEventId));
    if (matchIdx >= 0) {
      setLightboxIdx(matchIdx);
    }
  }, [targetEventId, events]);

  // 250ms search debounce
  useEffect(() => {
    const t = setTimeout(() => setDebouncedQuery(searchInput.trim()), 250);
    return () => clearTimeout(t);
  }, [searchInput]);

  useEffect(() => {
    if (uiProfile === 'family') return;
    try {
      localStorage.setItem(
        FILTER_STORAGE_KEY,
        JSON.stringify({ cameraId, alertLevel, quickFilter })
      );
    } catch {
      // ignore storage quota errors
    }
  }, [cameraId, alertLevel, quickFilter, uiProfile]);

  const buildFilterArgs = useCallback(() => {
    if (uiProfile === 'family') {
      return {
        cameraId: familyCameraId || undefined,
        onlyDeleted: false,
        limit: 100,
      };
    }
    return {
      cameraId: cameraId || undefined,
      alertLevel: alertLevel || undefined,
      startDate: startDate || undefined,
      endDate: endDate || undefined,
      q: debouncedQuery || undefined,
      hour: hourFilter !== null && hourFilter !== undefined ? hourFilter : undefined,
      hourStart: hourStartFilter !== null && hourStartFilter !== undefined ? hourStartFilter : undefined,
      hourEnd: hourEndFilter !== null && hourEndFilter !== undefined ? hourEndFilter : undefined,
      unacknowledgedOnly: quickFilter === 'unack',
      starredOnly: quickFilter === 'starred',
      falsePositiveOnly: quickFilter === 'fp',
      fallOnly: quickFilter === 'fall',
      onlyDeleted: quickFilter === 'trash',
      limit: 40,
    };
  }, [
    uiProfile,
    familyCameraId,
    cameraId,
    alertLevel,
    startDate,
    endDate,
    debouncedQuery,
    hourFilter,
    hourStartFilter,
    hourEndFilter,
    quickFilter,
  ]);

  const loadEvents = useCallback(
    async ({ force = false } = {}) => {
      const args = buildFilterArgs();
      // Skip doomed fetch if cameraId is stale and pruning effect is about to clear it
      if (args.cameraId && cameras.length > 0 && !cameras.some((c) => c.id === args.cameraId)) {
        return;
      }
      const queryKey = JSON.stringify({ ...args, refreshToken });
      if (!force && lastFetchedKeyRef.current === queryKey) {
        return;
      }
      lastFetchedKeyRef.current = queryKey;

      if (abortRef.current) abortRef.current.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;

      setLoading(true);
      setLoadError('');
      try {
        const [data, sum] = await Promise.all([
          api.listEvents({ ...args, signal: ctrl.signal }),
          api.getEventSummary().catch(() => null),
        ]);
        if (ctrl.signal.aborted) return;
        setEvents(data.items || []);
        setTotal(data.total || 0);
        setNextCursor(data.next_cursor || null);
        setHasMore(Boolean(data.has_more));
        setSelectedIds([]);
        if (sum) setLocalSummary(sum);
      } catch (err) {
        if (err.name !== 'AbortError') {
          lastFetchedKeyRef.current = '';
          setLoadError(err.message || 'Không tải được nhật ký sự kiện.');
          if (onToast) onToast('error', err.message);
        }
      } finally {
        if (!ctrl.signal.aborted) setLoading(false);
      }
    },
    [buildFilterArgs, cameras, refreshToken, onToast]
  );

  const loadMoreEvents = async () => {
    if (!nextCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const data = await api.listEvents({ ...buildFilterArgs(), cursor: nextCursor });
      setEvents((prev) => [...prev, ...(data.items || [])]);
      setNextCursor(data.next_cursor || null);
      setHasMore(Boolean(data.has_more));
    } catch (err) {
      if (onToast) onToast('error', err.message);
    } finally {
      setLoadingMore(false);
    }
  };

  const loadIncidents = useCallback(async () => {
    setLoadingIncidents(true);
    try {
      const data = await api.listIncidents(20);
      setIncidents(data || []);
    } catch (err) {
      if (onToast) onToast('error', err.message);
    } finally {
      setLoadingIncidents(false);
    }
  }, [onToast]);

  useEffect(() => {
    loadEvents();
    if (viewMode === 'incidents') loadIncidents();
    return () => abortRef.current?.abort();
  }, [loadEvents, loadIncidents, viewMode, refreshToken]);

  const runActionWithOptimisticUndo = useCallback(
    async (ids, action, label) => {
      const snapshot = events;
      // Optimistic UI update
      setEvents((prev) => {
        if (action === 'soft_delete' || action === 'restore') {
          return prev.filter((e) => !ids.includes(e.id));
        }
        return prev.map((e) => {
          if (!ids.includes(e.id)) return e;
          if (action === 'ack') return { ...e, acknowledged: true };
          if (action === 'star') return { ...e, is_starred: true };
          if (action === 'unstar') return { ...e, is_starred: false };
          if (action === 'false_positive') return { ...e, is_false_positive: true, acknowledged: true };
          if (action === 'clear_fp') return { ...e, is_false_positive: false };
          return e;
        });
      });

      try {
        await api.bulkEvents(ids, action);
        api.getEventSummary().then(setLocalSummary).catch(() => {});
        if (onDataMutated) onDataMutated();

        const undoActionMap = {
          soft_delete: 'restore',
          restore: 'soft_delete',
          star: 'unstar',
          unstar: 'star',
          false_positive: 'clear_fp',
        };
        const undoAction = undoActionMap[action];
        if (onToast) {
          onToast(
            'success',
            label || `Đã cập nhật ${ids.length} sự kiện.`,
            undoAction
              ? {
                  actionLabel: 'Hoàn tác (Undo)',
                  durationMs: 5000,
                  onAction: async () => {
                    await api.bulkEvents(ids, undoAction);
                    await loadEvents({ force: true });
                    if (onDataMutated) onDataMutated();
                  },
                }
              : {}
          );
        }
      } catch (err) {
        // Rollback optimistic change cleanly
        setEvents(snapshot);
        if (onToast) onToast('error', err.message);
      }
    },
    [events, loadEvents, onDataMutated, onToast]
  );

  const runPermanentDelete = async (ids) => {
    setConfirmPermanentBulk(false);
    try {
      await api.bulkEvents(ids, 'delete');
      if (onToast) onToast('success', `Đã xóa vĩnh viễn ${ids.length} sự kiện.`);
      await loadEvents({ force: true });
      if (onDataMutated) onDataMutated();
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  const isFamilyNeedReview = useCallback(
    (ev) =>
      ev.alert_level === 'RED' ||
      ev.alert_level === 'YELLOW' ||
      Boolean(ev.fall_detected) ||
      !ev.acknowledged,
    []
  );

  const familyCounts = useMemo(
    () => ({
      all: Math.max(total, events.length),
      need_review: events.filter(isFamilyNeedReview).length,
      starred: events.filter((ev) => Boolean(ev.is_starred)).length,
    }),
    [events, total, isFamilyNeedReview]
  );

  const familyFilteredEvents = useMemo(() => {
    if (familyTab === 'need_review') return events.filter(isFamilyNeedReview);
    if (familyTab === 'starred') return events.filter((ev) => Boolean(ev.is_starred));
    return events;
  }, [events, familyTab, isFamilyNeedReview]);

  const familyGroupedEvents = useMemo(() => {
    const groups = [];
    let currentLabel = null;
    familyFilteredEvents.forEach((ev, idx) => {
      const lbl = getDateGroupLabelVN(ev.created_at);
      if (lbl !== currentLabel) {
        currentLabel = lbl;
        groups.push({ label: lbl, items: [] });
      }
      groups[groups.length - 1].items.push({ ev, idx });
    });
    return groups;
  }, [familyFilteredEvents]);

  const selectedEvent =
    lightboxIdx >= 0
      ? (uiProfile === 'family' ? familyFilteredEvents[lightboxIdx] : events[lightboxIdx]) || null
      : null;

  const groupedEvents = useMemo(() => {
    const groups = [];
    let currentLabel = null;
    events.forEach((ev, idx) => {
      const lbl = getDateGroupLabelVN(ev.created_at);
      if (lbl !== currentLabel) {
        currentLabel = lbl;
        groups.push({ label: lbl, items: [] });
      }
      groups[groups.length - 1].items.push({ ev, idx });
    });
    return groups;
  }, [events]);

  const toggleSelect = (id) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const openEnrollModal = async (ev) => {
    setEnrollEvent(ev);
    setEnrollFaceId('');
    setEnrollNewName('');
    try {
      setKnownFaces(await api.listFaces());
    } catch {
      setKnownFaces([]);
    }
  };

  const handleConfirmEnroll = async (e) => {
    e.preventDefault();
    if (!enrollEvent) return;
    setEnrolling(true);
    try {
      const res = await api.enrollFaceFromEvent(enrollEvent.id, {
        face_id: enrollFaceId ? Number(enrollFaceId) : null,
        new_name: enrollFaceId ? null : enrollNewName,
        trust_level: enrollTrust,
      });
      if (onToast) {
        onToast('success', `Đã học khuôn mặt "${res.name}" (Chất lượng: ${res.quality_score}/100)`);
      }
      setEnrollEvent(null);
      await loadEvents({ force: true });
    } catch (err) {
      if (onToast) onToast('error', err.message);
    } finally {
      setEnrolling(false);
    }
  };

  const handleApplyIgnoreZone = async (ev) => {
    if (!ev.suggested_ignore_zone) return;
    try {
      await api.addIgnoreZone(ev.camera_id, ev.suggested_ignore_zone);
      if (onToast) onToast('success', 'Đã tạo Vùng bỏ qua (Ignore Mask) cho camera!');
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  const [analyzingId, setAnalyzingId] = useState(null);

  const handleManualAnalyzeAi = async (ev) => {
    if (analyzingId) return;
    setAnalyzingId(ev.id);
    try {
      const updated = await api.analyzeEventAi(ev.id);
      setEvents((prev) => prev.map((item) => (item.id === ev.id ? updated : item)));
      if (onToast) {
        onToast(
          'success',
          `Đã phân tích sâu sự kiện #${ev.id} (${updated.vision_model || 'Vision LLM'}).`
        );
      }
      if (onDataMutated) onDataMutated();
    } catch (err) {
      if (onToast) onToast('error', err.message);
    } finally {
      setAnalyzingId(null);
    }
  };

  const handleQuickSuggestEnroll = async (ev) => {
    if (!ev.suggested_face_id || !ev.suggested_face_name) return;
    try {
      const res = await api.enrollFaceFromEvent(ev.id, { face_id: ev.suggested_face_id });
      if (onToast) {
        onToast(
          'success',
          `Đã thêm mẫu khuôn mặt mới cho "${res.name || ev.suggested_face_name}" (CL: ${res.quality_score}/100).`
        );
      }
      await loadEvents({ force: true });
      if (onDataMutated) onDataMutated();
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  const BEHAVIOR_LABELS = {
    delivery: '📦 Giao hàng',
    package_event: '📦 Kiện hàng',
    passerby: '🚶 Đi ngang',
    loitering: '⏱️ Lảng vảng',
    fall_suspected: '⚠️ Nghi té ngã',
    intrusion_forbidden: '🚨 Xâm nhập vùng cấm',
    tamper_alert: '🛡️ Nghi phá hoại cam',
    possible_false_positive: '👻 Bóng ma 1 frame',
    suspicious_concealed: '🕵️ Che mặt khả nghi',
    family_activity: '🏠 Sinh hoạt gia đình',
    vehicle_arrival: '🚗 Xe ra/vào',
    normal_activity: 'Hoạt động thường',
    general_alert: 'Cảnh báo chung',
  };

  const getPairImages = (ev) => {
    if (!ev) return { raw: '', ann: '' };
    if (ev.burst_frames?.length > 0 && ev.burst_frames[burstIdx]) {
      return {
        raw: ev.burst_frames[burstIdx].raw_image_url || ev.raw_image_url,
        ann: ev.burst_frames[burstIdx].annotated_image_url || ev.annotated_image_url,
      };
    }
    return { raw: ev.raw_image_url, ann: ev.annotated_image_url };
  };

  const clearAllAdminFilters = useCallback(() => {
    setCameraId('');
    setAlertLevel('');
    setStartDate('');
    setEndDate('');
    setHourFilter(null);
    setHourStartFilter(null);
    setHourEndFilter(null);
    setQuickFilter('');
    setSearchInput('');
    setDebouncedQuery('');
  }, []);

  const activeFilterCount =
    (cameraId ? 1 : 0) +
    (alertLevel ? 1 : 0) +
    (startDate ? 1 : 0) +
    (endDate ? 1 : 0);

  const hasAnyActiveFilter =
    activeFilterCount > 0 ||
    Boolean(quickFilter) ||
    Boolean(searchInput) ||
    hourFilter !== null ||
    hourStartFilter !== null;

  // Family Mode: isolated state (ignores admin localStorage filters), calm tabs + counts & unified FamilyEventCard
  if (uiProfile === 'family') {
    const activeCamObj = familyCameraId
      ? cameras.find((c) => c.id === familyCameraId)
      : null;
    const familyTabs = [
      { id: 'all', label: 'Tất cả', count: familyCounts.all },
      { id: 'need_review', label: 'Cần xem', count: familyCounts.need_review },
      { id: 'starred', label: 'Đã lưu', count: familyCounts.starred },
    ];
    const emptyConfig =
      familyTab === 'need_review'
        ? {
            title: 'Không có việc nào cần xem thêm',
            description: 'Mọi sự việc gần đây đều đã được kiểm tra.',
          }
        : familyTab === 'starred'
          ? {
              title: 'Chưa lưu sự việc nào',
              description: 'Bấm "Lưu lại" trên các thẻ sự việc quan trọng để xem nhanh tại đây.',
            }
          : {
              title: activeCamObj
                ? `Camera "${activeCamObj.name}" chưa có sự việc nào`
                : 'Chưa có sự việc nào được ghi lại',
              description: activeCamObj
                ? 'Thử bấm "Xem tất cả camera" hoặc làm mới lại danh sách.'
                : 'Nhà cửa đang bình thường.',
            };

    return (
      <section className="space-y-5">
        {/* Top Controls: Calm Segmented Tabs + Reload + Optional Camera Reset */}
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div
            role="tablist"
            aria-label="Lọc nhật ký gia đình"
            className="grid w-full max-w-xl grid-cols-3 gap-1.5 rounded-2xl border border-line bg-subtle p-1.5"
          >
            {familyTabs.map((t) => {
              const active = familyTab === t.id;
              return (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => {
                    setLightboxIdx(-1);
                    setFamilyTab(t.id);
                  }}
                  className={`pressable flex min-h-[44px] items-center justify-center gap-1.5 rounded-xl px-2.5 py-2 text-sm font-semibold transition-all ${
                    active
                      ? 'bg-surface text-accent-text shadow-[var(--shadow-sm)] ring-1 ring-accent-border'
                      : 'text-secondary hover:text-ink'
                  }`}
                >
                  <span className="truncate">{t.label}</span>
                  <span
                    className={`rounded-full px-1.5 py-0.5 text-xs tabular-nums ${
                      active ? 'bg-accent-soft text-accent-text' : 'bg-surface/70 text-muted'
                    }`}
                  >
                    {t.count}
                  </span>
                </button>
              );
            })}
          </div>

          <Button
            size="md"
            variant="secondary"
            loading={loading}
            onClick={() => loadEvents({ force: true })}
            className="shrink-0 self-start sm:self-auto"
          >
            <RefreshCw className="h-4 w-4" />
            <span>Làm mới</span>
          </Button>
        </div>

        {/* Camera filter pill (if user came from a camera card or has >= 2 cameras) */}
        {(familyCameraId || cameras.length > 1) && (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setLightboxIdx(-1);
                setFamilyCameraId('');
              }}
              className={`pressable min-h-[40px] rounded-full border px-3.5 py-1.5 text-xs sm:text-sm font-medium transition-colors ${
                !familyCameraId
                  ? 'border-accent bg-accent-soft text-accent-text'
                  : 'border-line bg-surface text-secondary hover:text-ink'
              }`}
            >
              Tất cả camera
            </button>
            {cameras.map((cam) => {
              const active = familyCameraId === cam.id;
              return (
                <button
                  key={cam.id}
                  type="button"
                  onClick={() => {
                    setLightboxIdx(-1);
                    setFamilyCameraId(active ? '' : cam.id);
                  }}
                  className={`pressable min-h-[40px] rounded-full border px-3.5 py-1.5 text-xs sm:text-sm font-medium transition-colors ${
                    active
                      ? 'border-accent bg-accent-soft text-accent-text'
                      : 'border-line bg-surface text-secondary hover:text-ink'
                  }`}
                >
                  {cam.name}
                </button>
              );
            })}
          </div>
        )}

        {loading ? (
          <div className="space-y-3">
            <EventCardSkeleton />
            <EventCardSkeleton />
            <EventCardSkeleton />
          </div>
        ) : loadError ? (
          <Card className="border-[var(--status-danger-border)] bg-[var(--status-danger-soft)] p-5 space-y-3">
            <div className="flex items-start gap-3">
              <AlertOctagon className="h-6 w-6 shrink-0 text-[var(--status-danger)]" />
              <div>
                <div className="text-base font-bold text-[var(--status-danger)]">
                  Không tải được nhật ký sự kiện
                </div>
                <p className="mt-1 text-sm text-secondary">{loadError}</p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="lg" variant="primary" onClick={() => loadEvents({ force: true })}>
                <RefreshCw className="h-4 w-4" />
                <span>Thử lại</span>
              </Button>
            </div>
          </Card>
        ) : familyGroupedEvents.length === 0 ? (
          <EmptyState
            icon={CheckCircle2}
            title={emptyConfig.title}
            description={emptyConfig.description}
            action={
              <div className="flex flex-wrap justify-center gap-2">
                {familyCameraId && (
                  <Button
                    size="md"
                    variant="secondary"
                    onClick={() => setFamilyCameraId('')}
                  >
                    <span>Xem tất cả camera</span>
                  </Button>
                )}
                {familyTab !== 'all' && (
                  <Button
                    size="md"
                    variant="secondary"
                    onClick={() => setFamilyTab('all')}
                  >
                    <span>Xem tất cả sự việc</span>
                  </Button>
                )}
                <Button size="md" variant="primary" onClick={() => loadEvents({ force: true })}>
                  <RefreshCw className="h-4 w-4" />
                  <span>Tải lại</span>
                </Button>
              </div>
            }
          />
        ) : (
          <div className="space-y-6">
            {familyGroupedEvents.map((group) => (
              <div key={group.label} className="space-y-3">
                <div className="flex items-center justify-between border-b border-line pb-1.5">
                  <span className="text-xs font-bold uppercase tracking-wider text-muted">
                    {group.label}
                  </span>
                  <span className="text-xs font-medium text-muted tabular-nums">
                    {group.items.length} sự việc
                  </span>
                </div>
                <div className="space-y-3">
                  {group.items.map(({ ev, idx }) => {
                    const imgSrc = ev.annotated_image_url || ev.thumbnail_url || ev.raw_image_url;
                    return (
                      <FamilyEventCard
                        key={ev.id}
                        event={ev}
                        broken={Boolean(imgSrc && brokenImgIds[ev.id])}
                        onImageError={() =>
                          setBrokenImgIds((p) => ({ ...p, [ev.id]: true }))
                        }
                        onAck={(item) =>
                          runActionWithOptimisticUndo([item.id], 'ack', 'Đã đánh dấu Ổn rồi.')
                        }
                        onZoom={() => {
                          setLightboxIdx(idx);
                          setBurstIdx(0);
                        }}
                        showStarAction
                        onToggleStar={(item) =>
                          runActionWithOptimisticUndo(
                            [item.id],
                            item.is_starred ? 'unstar' : 'star',
                            item.is_starred ? 'Đã bỏ lưu sự kiện.' : 'Đã lưu sự kiện quan trọng.'
                          )
                        }
                      />
                    );
                  })}
                </div>
              </div>
            ))}

            {hasMore && (
              <div className="flex justify-center pt-2">
                <Button
                  size="lg"
                  variant="secondary"
                  loading={loadingMore}
                  onClick={loadMoreEvents}
                >
                  <span>Xem thêm sự việc cũ hơn</span>
                </Button>
              </div>
            )}
          </div>
        )}

        <ImageLightbox
          uiProfile="family"
          event={selectedEvent}
          pair={selectedEvent ? getPairImages(selectedEvent) : undefined}
          hasPrev={lightboxIdx > 0}
          hasNext={lightboxIdx >= 0 && lightboxIdx < familyFilteredEvents.length - 1}
          onPrev={() => {
            if (lightboxIdx > 0) {
              setLightboxIdx(lightboxIdx - 1);
              setBurstIdx(0);
            }
          }}
          onNext={() => {
            if (lightboxIdx < familyFilteredEvents.length - 1) {
              setLightboxIdx(lightboxIdx + 1);
              setBurstIdx(0);
            }
          }}
          onAck={
            selectedEvent
              ? () =>
                  runActionWithOptimisticUndo(
                    [selectedEvent.id],
                    'ack',
                    'Đã đánh dấu Ổn rồi.'
                  )
              : undefined
          }
          onToggleStar={
            selectedEvent
              ? () =>
                  runActionWithOptimisticUndo(
                    [selectedEvent.id],
                    selectedEvent.is_starred ? 'unstar' : 'star',
                    selectedEvent.is_starred ? 'Đã bỏ lưu sự kiện.' : 'Đã lưu sự kiện quan trọng.'
                  )
              : undefined
          }
          onClose={() => setLightboxIdx(-1)}
        />
      </section>
    );
  }

  return (
    <section className="space-y-4">
      {/* Print Header */}
      <div className="hidden print:block border-b pb-3 mb-4">
        <h2 className="text-xl font-bold">Báo cáo Sự cố An ninh — HomeGuard AI</h2>
        <p className="text-xs text-muted">
          Xuất lúc: {formatDateTimeVN(new Date())} • Tổng cộng {total} sự kiện
        </p>
      </div>

      {/* Unified 1-Toolbar + 1-Chip-Row Header */}
      <Card padding="p-3.5 sm:p-4" className="no-print space-y-3 overflow-visible">
        <div className="flex flex-wrap items-center justify-between gap-2">
          {/* Search Input */}
          <div className="relative min-w-0 flex-1 basis-[220px] max-w-md">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" />
            <Input
              type="text"
              placeholder="Tìm mô tả AI, camera, người quen, biển số..."
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              className="pl-9 pr-9"
            />
            {searchInput && (
              <button
                type="button"
                onClick={() => setSearchInput('')}
                aria-label="Xóa từ khóa"
                className="absolute right-1 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center text-muted hover:text-ink"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          {/* Right Controls: Bộ lọc (Popover desktop / Sheet mobile) + View Switch + Xuất + Refresh */}
          <div className="flex flex-wrap items-center gap-2">
            {/* Filter Trigger (mobile opens Bottom Sheet Modal, desktop opens Popover) */}
            <div className="relative">
              <Button
                ref={filterBtnRef}
                variant={activeFilterCount > 0 ? 'subtle' : 'secondary'}
                size="sm"
                onClick={() => {
                  if (typeof window !== 'undefined' && window.innerWidth < 640) {
                    setFilterSheetOpen(true);
                  } else {
                    setDesktopFilterOpen((v) => !v);
                  }
                }}
              >
                <Filter className={`h-3.5 w-3.5 ${activeFilterCount > 0 ? 'text-accent-text' : ''}`} />
                <span>Bộ lọc</span>
                {activeFilterCount > 0 && (
                  <span className="flex h-4 min-w-[16px] items-center justify-center rounded-full bg-accent px-1 text-[10px] font-bold text-accent-fg tabular-nums">
                    {activeFilterCount}
                  </span>
                )}
              </Button>

              <DropdownMenu
                open={desktopFilterOpen}
                onClose={() => setDesktopFilterOpen(false)}
                triggerRef={filterBtnRef}
                widthClass="sm:w-80"
                ariaLabel="Bộ lọc nâng cao"
              >
                <div className="space-y-3 p-1.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-ink">Bộ lọc chi tiết</span>
                    {activeFilterCount > 0 && (
                      <button
                        type="button"
                        onClick={() => {
                          setCameraId('');
                          setAlertLevel('');
                          setStartDate('');
                          setEndDate('');
                        }}
                        className="text-[11px] font-medium text-accent-text hover:underline"
                      >
                        Xóa lọc
                      </button>
                    )}
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-muted">Camera</label>
                    <Select value={cameraId} onChange={(e) => setCameraId(e.target.value)}>
                      <option value="">Tất cả camera</option>
                      {cameras.map((cam) => (
                        <option key={cam.id} value={cam.id}>
                          {cam.name}
                        </option>
                      ))}
                    </Select>
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-muted">Mức độ</label>
                    <Select value={alertLevel} onChange={(e) => setAlertLevel(e.target.value)}>
                      <option value="">Tất cả</option>
                      <option value="RED">RED</option>
                      <option value="YELLOW">YELLOW</option>
                      <option value="GREEN">GREEN</option>
                    </Select>
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className="mb-1 block text-[11px] font-medium text-muted">Từ ngày</label>
                      <Input
                        type="date"
                        value={startDate}
                        onChange={(e) => setStartDate(e.target.value)}
                        className="tabular-nums"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-[11px] font-medium text-muted">Đến ngày</label>
                      <Input
                        type="date"
                        value={endDate}
                        onChange={(e) => setEndDate(e.target.value)}
                        className="tabular-nums"
                      />
                    </div>
                  </div>
                </div>
              </DropdownMenu>
            </div>

            <SegmentedControl
              options={VIEW_TABS}
              value={viewMode}
              onChange={setViewMode}
              accent
              className="w-48 sm:w-56"
            />

            {/* Export Menu (In / PDF + CSV) */}
            <div className="relative">
              <Button
                ref={exportBtnRef}
                variant="secondary"
                size="sm"
                onClick={() => setExportMenuOpen((v) => !v)}
              >
                <Download className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Xuất</span>
                <ChevronDown className="h-3 w-3 text-muted" />
              </Button>

              <DropdownMenu
                open={exportMenuOpen}
                onClose={() => setExportMenuOpen(false)}
                triggerRef={exportBtnRef}
                widthClass="sm:w-44"
                ariaLabel="Xuất dữ liệu sự kiện"
              >
                <button
                  type="button"
                  onClick={() => {
                    setExportMenuOpen(false);
                    window.print();
                  }}
                  className="flex min-h-[38px] w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-ink hover:bg-subtle"
                >
                  <Printer className="h-3.5 w-3.5 text-muted" />
                  <span>In / Xuất PDF</span>
                </button>
                <a
                  href={api.exportEventsCsvUrl({ cameraId, alertLevel, startDate, endDate })}
                  onClick={() => setExportMenuOpen(false)}
                  className="flex min-h-[38px] w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-ink hover:bg-subtle"
                >
                  <Download className="h-3.5 w-3.5 text-muted" />
                  <span>Tải file CSV</span>
                </a>
              </DropdownMenu>
            </div>

            <Button
              variant="secondary"
              size="sm"
              onClick={() => loadEvents({ force: true })}
              disabled={loading}
              title={`Đang hiển thị ${total} sự kiện khớp bộ lọc hiện tại — bấm để làm mới`}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              <span>Làm mới</span>
              <span className="text-[11px] text-muted tabular-nums">({total})</span>
            </Button>

            {isAdmin && onOpenCleanup && (
              <Button variant="subtle" size="sm" onClick={onOpenCleanup}>
                <Trash2 className="h-3.5 w-3.5 text-muted" />
                <span className="hidden lg:inline">Dọn lịch sử</span>
              </Button>
            )}
          </div>
        </div>

        {/* Single Concise Quick Filter Chip Row (Synced 1:1 with backend summary counts) */}
        <div className="touch-scroll-x flex items-center gap-1.5 overflow-x-auto border-t border-line pt-2.5 sm:flex-wrap">
          {[
            ['', 'Tất cả', localSummary?.active_total],
            ['unack', 'Chưa xử lý', localSummary?.unhandled_count],
            ['starred', 'Đã lưu sao', localSummary?.starred_count],
            ['fp', 'Báo nhầm', localSummary?.false_positive_count],
            ['fall', 'Té ngã', localSummary?.fall_count],
            ['trash', 'Thùng rác', localSummary?.trashed_count],
          ].map(([val, label, cnt]) => (
            <button
              key={val}
              type="button"
              onClick={() => setQuickFilter(val)}
              className={`pressable min-h-[36px] sm:min-h-[30px] shrink-0 whitespace-nowrap rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                quickFilter === val
                  ? val === 'trash'
                    ? 'border-[var(--status-danger-border)] bg-[var(--status-danger-soft)] font-semibold text-[var(--status-danger)]'
                    : 'border-accent-border bg-accent-soft font-semibold text-accent-text'
                  : 'border-line bg-surface text-muted hover:border-strong hover:text-ink'
              }`}
            >
              <span>{label}</span>
              {cnt !== undefined && cnt !== null && (
                <span className="ml-1 opacity-80 tabular-nums">({cnt})</span>
              )}
            </button>
          ))}

          {cameraId && (
            <button
              type="button"
              onClick={() => setCameraId('')}
              className="inline-flex min-h-[36px] sm:min-h-[30px] shrink-0 whitespace-nowrap items-center gap-1 rounded-full border border-accent-border bg-accent-soft px-3 py-1 text-xs font-medium text-accent-text"
            >
              <span>Camera: {cameras.find((c) => c.id === cameraId)?.name || cameraId}</span>
              <X className="h-3 w-3" />
            </button>
          )}

          {alertLevel && (
            <button
              type="button"
              onClick={() => setAlertLevel('')}
              className="inline-flex min-h-[36px] sm:min-h-[30px] shrink-0 whitespace-nowrap items-center gap-1 rounded-full border border-accent-border bg-accent-soft px-3 py-1 text-xs font-medium text-accent-text"
            >
              <span>Mức: {alertLevel}</span>
              <X className="h-3 w-3" />
            </button>
          )}

          {(startDate || endDate) && (
            <button
              type="button"
              onClick={() => {
                setStartDate('');
                setEndDate('');
              }}
              className="inline-flex min-h-[36px] sm:min-h-[30px] shrink-0 whitespace-nowrap items-center gap-1 rounded-full border border-accent-border bg-accent-soft px-3 py-1 text-xs font-medium text-accent-text tabular-nums"
            >
              <span>
                Ngày: {startDate === endDate ? startDate : `${startDate || '…'} → ${endDate || '…'}`}
              </span>
              <X className="h-3 w-3" />
            </button>
          )}

          {hourFilter !== null && hourFilter !== undefined && (
            <button
              type="button"
              onClick={() => setHourFilter(null)}
              className="inline-flex min-h-[36px] sm:min-h-[30px] shrink-0 whitespace-nowrap items-center gap-1 rounded-full border border-accent-border bg-accent-soft px-3 py-1 text-xs font-medium text-accent-text tabular-nums"
            >
              <span>Khung {String(hourFilter).padStart(2, '0')}:00–{String(hourFilter).padStart(2, '0')}:59</span>
              <X className="h-3 w-3" />
            </button>
          )}

          {hourStartFilter !== null && hourStartFilter !== undefined && (
            <button
              type="button"
              onClick={() => {
                setHourStartFilter(null);
                setHourEndFilter(null);
              }}
              className="inline-flex min-h-[36px] sm:min-h-[30px] shrink-0 whitespace-nowrap items-center gap-1 rounded-full border border-accent-border bg-accent-soft px-3 py-1 text-xs font-medium text-accent-text tabular-nums"
            >
              <span>
                Khung {String(hourStartFilter).padStart(2, '0')}:00–{String(hourEndFilter ?? hourStartFilter).padStart(2, '0')}:59
              </span>
              <X className="h-3 w-3" />
            </button>
          )}
        </div>
      </Card>

      {viewMode === 'incidents' ? (
        loadingIncidents ? (
          <div className="space-y-3">
            <EventCardSkeleton />
            <EventCardSkeleton />
          </div>
        ) : incidents.length === 0 ? (
          <EmptyState
            icon={SlidersHorizontal}
            title="Chưa có chuỗi sự cố nào"
            description="Các cảnh báo YELLOW/RED/Té ngã nối tiếp trong cửa sổ 5 phút sẽ tự động được gộp thành hành trình đa camera tại đây."
          />
        ) : (
          <div className="space-y-3">
            {incidents.map((inc) => {
              const isOpen = Boolean(expandedIncidentIds[inc.incident_id]);
              return (
                <Card key={inc.incident_id} className="p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={LEVEL_TONE[inc.max_alert_level] || 'yellow'}>
                          {inc.has_fall ? 'TÉ NGÃ' : inc.max_alert_level}
                        </Badge>
                        <span className="text-sm font-semibold text-ink tabular-nums">
                          {inc.journey
                            .map((s) => `${s.camera_name} ${formatTimeVN(s.created_at).slice(0, 5)}`)
                            .join(' → ')}
                        </span>
                      </div>
                      <div className="text-xs text-muted tabular-nums break-words">
                        Mã: <code className="break-all">{inc.incident_id}</code> • {inc.event_count} ảnh •{' '}
                        {formatDateTimeVN(inc.started_at)} → {formatTimeVN(inc.ended_at)}
                        {inc.acknowledged_all && ' • Đã xác nhận hết'}
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5">
                      {!inc.acknowledged_all && (
                        <Button
                          size="xs"
                          variant="success"
                          onClick={async () => {
                            await api.acknowledgeIncident(inc.incident_id);
                            if (onToast) onToast('success', `Đã xác nhận toàn bộ sự cố ${inc.incident_id}.`);
                            await loadIncidents();
                            if (onDataMutated) onDataMutated();
                          }}
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          <span>Xác nhận cả sự cố</span>
                        </Button>
                      )}
                      <Button
                        size="xs"
                        variant="secondary"
                        onClick={() =>
                          setExpandedIncidentIds((p) => ({
                            ...p,
                            [inc.incident_id]: !p[inc.incident_id],
                          }))
                        }
                      >
                        <ChevronDown className={`h-3.5 w-3.5 transition ${isOpen ? 'rotate-180' : ''}`} />
                        <span>{isOpen ? 'Thu gọn' : 'Chi tiết'}</span>
                      </Button>
                    </div>
                  </div>

                  {isOpen && (
                    <div className="grid grid-cols-1 gap-2.5 border-t border-line pt-3 sm:grid-cols-2 lg:grid-cols-3">
                      {inc.journey.map((step) => (
                        <div
                          key={step.event_id}
                          className="flex gap-2.5 rounded-xl border border-line bg-subtle p-2.5 text-xs"
                        >
                          {(step.thumbnail_url || step.annotated_image_url) &&
                          !brokenImgIds[`inc-${step.event_id}`] ? (
                            <img
                              src={step.thumbnail_url || step.annotated_image_url}
                              alt={`Event ${step.event_id}`}
                              loading="lazy"
                              onError={() =>
                                setBrokenImgIds((p) => ({ ...p, [`inc-${step.event_id}`]: true }))
                              }
                              className="h-14 w-20 shrink-0 rounded-lg border border-line bg-black object-cover"
                            />
                          ) : (
                            <div className="flex h-14 w-20 shrink-0 items-center justify-center rounded-lg border border-line bg-surface text-muted">
                              <VideoOff className="h-4 w-4 opacity-70" />
                            </div>
                          )}
                          <div className="min-w-0 flex-1 space-y-0.5">
                            <div className="flex items-center justify-between gap-1">
                              <span className="truncate font-semibold text-ink">{step.camera_name}</span>
                              <div className="flex items-center gap-1">
                                {step.risk_score !== null && step.risk_score !== undefined && (
                                  <Badge
                                    tone={step.risk_score >= 70 ? 'red' : step.risk_score >= 40 ? 'yellow' : 'green'}
                                    className="tabular-nums"
                                  >
                                    R:{step.risk_score}
                                  </Badge>
                                )}
                                <Badge tone={LEVEL_TONE[step.alert_level] || 'yellow'}>
                                  {step.fall_detected ? 'TÉ NGÃ' : step.alert_level}
                                </Badge>
                              </div>
                            </div>
                            <div className="text-[11px] text-muted tabular-nums">
                              {formatTimeVN(step.created_at)} • #{step.event_id}
                            </div>
                            {(step.reid_match_camera || step.reid_matched_camera) && step.reid_match_score >= 0.72 && (
                              <div className="text-[10px] font-medium text-[#065F46] dark:text-[#6EE7B7] tabular-nums">
                                🔗 Khớp đối tượng từ {step.reid_match_camera || step.reid_matched_camera} ({Math.round(step.reid_match_score * 100)}%)
                              </div>
                            )}
                            <div className="line-clamp-2 text-[11px] text-secondary">
                              {step.ai_description || step.notes}
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </Card>
              );
            })}
          </div>
        )
      ) : loading ? (
        <div className="space-y-3">
          <EventCardSkeleton />
          <EventCardSkeleton />
          <EventCardSkeleton />
        </div>
      ) : loadError ? (
        <Card className="border-[var(--status-danger-border)] bg-[var(--status-danger-soft)] p-5 space-y-3">
          <div className="flex items-start gap-3">
            <AlertOctagon className="h-5 w-5 shrink-0 text-[var(--status-danger)]" />
            <div>
              <div className="text-sm font-bold text-[var(--status-danger)]">
                Không tải được danh sách sự kiện
              </div>
              <p className="mt-1 text-xs text-secondary">{loadError}</p>
            </div>
          </div>
          <Button size="sm" variant="primary" onClick={() => loadEvents({ force: true })}>
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Thử lại</span>
          </Button>
        </Card>
      ) : groupedEvents.length === 0 ? (
        <EmptyState
          icon={SlidersHorizontal}
          title={quickFilter === 'trash' ? 'Thùng rác đang trống' : 'Chưa có sự kiện nào khớp bộ lọc'}
          description={
            quickFilter === 'trash'
              ? 'Sự kiện bị xóa sẽ nằm tại đây 7 ngày để bạn khôi phục nếu xóa nhầm.'
              : 'Hãy thử bỏ bộ lọc hiện tại, đổi ngày tìm kiếm hoặc gửi ảnh từ Simulator.'
          }
          action={
            hasAnyActiveFilter && (
              <Button size="sm" variant="secondary" onClick={clearAllAdminFilters}>
                Xóa toàn bộ bộ lọc
              </Button>
            )
          }
        />
      ) : (
        <div className="space-y-6">
          {groupedEvents.map((group) => (
            <div key={group.label} className="space-y-3">
              <div className="sticky top-[calc(3.5rem+env(safe-area-inset-top))] md:top-0 z-10 -mx-1 bg-canvas/90 px-2 py-1.5 backdrop-blur">
                <span className="text-xs font-bold uppercase tracking-wider text-muted">
                  {group.label} ({group.items.length})
                </span>
              </div>

              <div className="space-y-3">
                {group.items.map(({ ev, idx }) => {
                  const techOpen = Boolean(expandedTechIds[ev.id]);
                  const faceNames = (ev.matched_faces || []).map((f) => f.name).filter(Boolean);
                  const isCrit = ev.alert_level === 'RED' || ev.fall_detected;
                  const isWarn = ev.alert_level === 'YELLOW' && !ev.fall_detected;
                  const leftBarColor = isCrit
                    ? 'bg-[var(--status-danger)]'
                    : isWarn
                      ? 'bg-[var(--status-warn)]'
                      : 'bg-[var(--status-safe)]';
                  const cardMenuOpen = openCardMenuId === ev.id;

                  return (
                    <Card
                      key={ev.id}
                      padding="p-3.5 sm:p-4"
                      className="print-card relative flex flex-col gap-3.5 sm:flex-row sm:items-start overflow-visible transition-colors hover:border-strong"
                    >
                      {/* Thin 3px Left Severity Accent Bar */}
                      <span
                        aria-hidden="true"
                        className={`hidden sm:block absolute left-0 top-3 bottom-3 w-[3px] rounded-r-full ${leftBarColor}`}
                      />

                      {/* Thumbnail 16:10 with z-10 minimal badges & safe VideoOff fallback */}
                      <div
                        onClick={() => {
                          setLightboxIdx(idx);
                          setBurstIdx(0);
                        }}
                        className="group relative aspect-[16/10] w-full shrink-0 cursor-pointer overflow-hidden rounded-xl bg-subtle sm:w-56"
                      >
                        {(ev.thumbnail_url || ev.annotated_image_url) && !brokenImgIds[ev.id] ? (
                          <img
                            src={ev.thumbnail_url || ev.annotated_image_url}
                            alt={`Event ${ev.id}`}
                            loading="lazy"
                            decoding="async"
                            onError={() => setBrokenImgIds((p) => ({ ...p, [ev.id]: true }))}
                            className="h-full w-full object-cover transition-transform duration-300 ease-out-expo group-hover:scale-[1.02]"
                          />
                        ) : (
                          <div className="flex h-full w-full flex-col items-center justify-center gap-1 bg-subtle text-muted">
                            <VideoOff className="h-5 w-5 opacity-70" />
                            <span className="text-[11px]">Không có ảnh</span>
                          </div>
                        )}
                        <div className="relative z-10 pointer-events-none absolute left-2 top-2 flex flex-wrap gap-1">
                          <Badge tone={LEVEL_TONE[ev.alert_level] || 'green'}>
                            {getAlertLabel(ev.alert_level, ev.fall_detected, uiProfile)}
                          </Badge>
                          {ev.burst_frames?.length > 1 && (
                            <Badge tone="neutral" className="tabular-nums bg-black/65 text-white border-white/15">
                              {getUiProfileConfig(uiProfile).badges.burst} ({ev.burst_frames.length})
                            </Badge>
                          )}
                          {(ev.suspicious_flags || []).some((fl) => fl.startsWith('tamper_')) && (
                            <Badge tone="danger">{getUiProfileConfig(uiProfile).badges.tamper}</Badge>
                          )}
                          {(ev.suspicious_flags || []).includes('package_missing') && (
                            <Badge tone="danger">Mất hàng</Badge>
                          )}
                        </div>
                        <input
                          type="checkbox"
                          checked={selectedIds.includes(ev.id)}
                          onClick={(e) => e.stopPropagation()}
                          onChange={() => toggleSelect(ev.id)}
                          className="no-print absolute bottom-2 left-2 z-10 h-4 w-4 rounded"
                        />
                      </div>

                      <div className="min-w-0 flex-1 space-y-2">
                        {/* Tier 1: Camera + Time + Identity / Risk */}
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5 text-xs">
                            <span className="font-semibold text-ink">
                              {ev.camera_name || ev.camera_id}
                            </span>
                            <span className="text-muted tabular-nums">
                              • {formatTimeVN(ev.created_at)}
                            </span>
                            {faceNames.length > 0 ? (
                              <Badge tone="safe">{faceNames.join(', ')}</Badge>
                            ) : ev.person_count > 0 ? (
                              <Badge tone="danger">{ev.person_count} người lạ</Badge>
                            ) : null}
                            {ev.risk_score !== null && ev.risk_score !== undefined && (
                              <Badge
                                tone={ev.risk_score >= 70 ? 'danger' : ev.risk_score >= 40 ? 'warn' : 'safe'}
                              >
                                Risk {ev.risk_score}
                              </Badge>
                            )}
                            {(ev.reid_match_camera || ev.reid_matched_camera) && ev.reid_match_score >= 0.72 && (
                              <Badge tone="brand">
                                Re-ID {ev.reid_match_camera || ev.reid_matched_camera}
                              </Badge>
                            )}
                          </div>

                          <div className="flex items-center gap-1">
                            {ev.is_starred && <Badge tone="warn">Đã lưu</Badge>}
                            {ev.is_false_positive && <Badge tone="neutral">Báo nhầm</Badge>}
                            {ev.acknowledged && <Badge tone="safe">Đã xem</Badge>}
                          </div>
                        </div>

                        {/* Tier 2: Prominent AI Description (2-line scannable) */}
                        <p className="line-clamp-2 text-sm font-medium text-ink leading-snug">
                          {formatFriendlyEvent(ev, uiProfile)}
                        </p>

                        {/* Tier 3: Streamlined Actions (An toàn, Lưu sao, Chi tiết, ... Overflow Menu) */}
                        <div className="no-print flex flex-wrap items-center justify-between gap-2 pt-0.5">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {quickFilter === 'trash' ? (
                              <>
                                <Button
                                  size="xs"
                                  variant="success"
                                  onClick={() =>
                                    runActionWithOptimisticUndo([ev.id], 'restore', 'Đã khôi phục sự kiện.')
                                  }
                                >
                                  <RotateCcw className="h-3.5 w-3.5" />
                                  <span>Khôi phục</span>
                                </Button>
                                {isAdmin && (
                                  <Button
                                    size="xs"
                                    variant="danger"
                                    onClick={() => runPermanentDelete([ev.id])}
                                  >
                                    <Trash2 className="h-3.5 w-3.5" />
                                    <span>Xóa vĩnh viễn</span>
                                  </Button>
                                )}
                              </>
                            ) : (
                              <>
                                {!ev.acknowledged && (
                                  <Button
                                    size="xs"
                                    variant="success"
                                    onClick={() =>
                                      runActionWithOptimisticUndo([ev.id], 'ack', 'Đã xác nhận An toàn.')
                                    }
                                  >
                                    <CheckCircle2 className="h-3.5 w-3.5" />
                                    <span>An toàn</span>
                                  </Button>
                                )}
                                <Button
                                  size="xs"
                                  variant={ev.is_starred ? 'primary' : 'secondary'}
                                  onClick={() =>
                                    runActionWithOptimisticUndo(
                                      [ev.id],
                                      ev.is_starred ? 'unstar' : 'star',
                                      ev.is_starred ? 'Đã bỏ sao.' : 'Đã lưu sao quan trọng.'
                                    )
                                  }
                                >
                                  <Star className="h-3.5 w-3.5" />
                                  <span>{ev.is_starred ? 'Bỏ sao' : 'Lưu sao'}</span>
                                </Button>

                                <div className="relative">
                                  <Button
                                    size="xs"
                                    variant="subtle"
                                    aria-label="Thêm thao tác"
                                    onClick={() =>
                                      setOpenCardMenuId(cardMenuOpen ? null : ev.id)
                                    }
                                  >
                                    <MoreHorizontal className="h-3.5 w-3.5" />
                                  </Button>

                                  {cardMenuOpen && (
                                    <div className="anim-scale-in absolute bottom-full left-0 z-30 mb-1.5 w-52 rounded-xl border border-line bg-surface p-1.5 shadow-elevated space-y-0.5 text-xs">
                                      <button
                                        type="button"
                                        onClick={() => {
                                          setOpenCardMenuId(null);
                                          runActionWithOptimisticUndo(
                                            [ev.id],
                                            ev.is_false_positive ? 'clear_fp' : 'false_positive',
                                            ev.is_false_positive ? 'Đã bỏ nhãn Báo nhầm.' : 'Đã đánh dấu Báo nhầm.'
                                          );
                                        }}
                                        className="flex min-h-[34px] w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-ink hover:bg-subtle"
                                      >
                                        <AlertOctagon className="h-3.5 w-3.5 text-muted" />
                                        <span>{ev.is_false_positive ? 'Hủy báo nhầm' : 'Báo nhầm'}</span>
                                      </button>
                                      <button
                                        type="button"
                                        disabled={analyzingId === ev.id}
                                        onClick={() => {
                                          setOpenCardMenuId(null);
                                          handleManualAnalyzeAi(ev);
                                        }}
                                        className="flex min-h-[34px] w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-ink hover:bg-subtle disabled:opacity-50"
                                      >
                                        <Sparkles className="h-3.5 w-3.5 text-accent-text" />
                                        <span>{analyzingId === ev.id ? 'Đang soi AI...' : 'Phân tích sâu bằng AI'}</span>
                                      </button>
                                      {isAdmin && ev.suggested_face_id && ev.suggested_face_name && (
                                        <button
                                          type="button"
                                          onClick={() => {
                                            setOpenCardMenuId(null);
                                            handleQuickSuggestEnroll(ev);
                                          }}
                                          className="flex min-h-[34px] w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left font-medium text-accent-text hover:bg-accent-soft"
                                        >
                                          <UserPlus className="h-3.5 w-3.5" />
                                          <span>Thêm mẫu: {ev.suggested_face_name}</span>
                                        </button>
                                      )}
                                      {isAdmin && ev.person_count > 0 && (
                                        <button
                                          type="button"
                                          onClick={() => {
                                            setOpenCardMenuId(null);
                                            openEnrollModal(ev);
                                          }}
                                          className="flex min-h-[34px] w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-ink hover:bg-subtle"
                                        >
                                          <UserPlus className="h-3.5 w-3.5 text-muted" />
                                          <span>Thêm mặt mới</span>
                                        </button>
                                      )}
                                      {isAdmin && ev.suggested_ignore_zone && (
                                        <button
                                          type="button"
                                          onClick={() => {
                                            setOpenCardMenuId(null);
                                            handleApplyIgnoreZone(ev);
                                          }}
                                          className="flex min-h-[34px] w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-ink hover:bg-subtle"
                                        >
                                          <Ban className="h-3.5 w-3.5 text-[var(--status-warn)]" />
                                          <span>Tạo vùng bỏ qua</span>
                                        </button>
                                      )}
                                      <button
                                        type="button"
                                        onClick={() => {
                                          setOpenCardMenuId(null);
                                          runActionWithOptimisticUndo(
                                            [ev.id],
                                            'soft_delete',
                                            'Đã chuyển sự kiện vào Thùng rác (7 ngày).'
                                          );
                                        }}
                                        className="flex min-h-[34px] w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-[var(--status-danger)] hover:bg-[var(--status-danger-soft)]"
                                      >
                                        <Trash2 className="h-3.5 w-3.5" />
                                        <span>Chuyển vào Thùng rác</span>
                                      </button>
                                    </div>
                                  )}
                                </div>
                              </>
                            )}
                          </div>

                          <button
                            type="button"
                            onClick={() =>
                              setExpandedTechIds((p) => ({ ...p, [ev.id]: !p[ev.id] }))
                            }
                            className="inline-flex min-h-[32px] items-center gap-1 rounded-lg px-2 text-[11px] font-medium text-muted hover:bg-subtle hover:text-ink"
                          >
                            <span>Chi tiết</span>
                            <ChevronDown
                              className={`h-3.5 w-3.5 transition-transform duration-150 ${techOpen ? 'rotate-180' : ''}`}
                            />
                          </button>
                        </div>

                        {techOpen && (
                          <div className="rounded-lg border border-line bg-elevated px-3 py-2 text-[11px] text-muted tabular-nums space-y-1">
                            <div>
                              Event #{ev.id} • Source: {ev.source} • Enhanced:{' '}
                              {ev.enhanced_applied ? 'CLAHE+Gamma ON' : 'OFF'} • Objects:{' '}
                              {(ev.detected_classes || []).join(', ') || 'none'}
                            </div>
                            <div>
                              F10 Té ngã:{' '}
                              {ev.fall_detected
                                ? `PHÁT HIỆN (${Math.round((ev.fall_confidence || 0) * 100)}%)${ev.fall_reason_vi ? ` — ${ev.fall_reason_vi}` : ''}`
                                : ev.camera_fall_enabled
                                  ? 'Đang bật (không phát hiện té ngã)'
                                  : 'Đang tắt trên camera (bật F10 ở trang Camera/Tổng quan nếu muốn nhận cảnh báo té ngã)'}
                            </div>
                            {ev.vision_provider && (
                              <div>
                                Vision LLM: {ev.vision_provider} / {ev.vision_model} (
                                {ev.vision_latency_ms || 0} ms) • Risk: {ev.risk_hint || 'n/a'}
                                {ev.risk_score !== null && ev.risk_score !== undefined ? ` (${ev.risk_score}/100)` : ''}
                                {ev.behavior_tag ? ` • Tag: ${ev.behavior_tag}` : ''}
                              </div>
                            )}
                            {ev.pose_fall_score !== null && ev.pose_fall_score !== undefined && (
                              <div>
                                Pose Offline: {ev.pose_label || 'detected'} (fall_score={ev.pose_fall_score})
                              </div>
                            )}
                            <div>
                              Cascade Gate: {ev.llm_gate_decision || 'n/a'} • Ghost 1-frame:{' '}
                              {ev.transient_single_frame ? 'YES' : 'NO'}
                              {ev.spoof_risk_score !== null && ev.spoof_risk_score !== undefined
                                ? ` • Spoof heuristic: ${ev.spoof_risk_score}`
                                : ''}
                            </div>
                            {ev.matched_faces?.length > 0 && (
                              <div>Faces: {JSON.stringify(ev.matched_faces)}</div>
                            )}
                            <div>Rule log: {ev.notes}</div>
                          </div>
                        )}
                      </div>
                    </Card>
                  );
                })}
              </div>
            </div>
          ))}

          {hasMore && (
            <div className="no-print flex justify-center pt-2">
              <Button variant="secondary" size="sm" onClick={loadMoreEvents} disabled={loadingMore}>
                {loadingMore ? 'Đang tải...' : 'Xem thêm sự kiện cũ hơn'}
              </Button>
            </div>
          )}
        </div>
      )}

      {/* Floating Bulk Action Bar */}
      <div
        className={`no-print glass-chrome fixed inset-x-3 bottom-[calc(4.75rem+env(safe-area-inset-bottom))] z-30 mx-auto flex max-w-2xl flex-wrap items-center justify-between gap-2 rounded-2xl border border-line px-3.5 py-2.5 shadow-elevated transition-all duration-250 ease-out-expo md:bottom-5 ${
          selectedIds.length > 0
            ? 'translate-y-0 opacity-100'
            : 'pointer-events-none translate-y-24 opacity-0'
        }`}
      >
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-ink tabular-nums">
            Đã chọn {selectedIds.length} sự kiện
          </span>
          <button
            type="button"
            onClick={() => setSelectedIds([])}
            className="text-[11px] text-muted hover:text-ink"
          >
            Bỏ chọn
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {quickFilter === 'trash' ? (
            <>
              <Button
                size="xs"
                variant="success"
                onClick={() =>
                  runActionWithOptimisticUndo(selectedIds, 'restore', 'Đã khôi phục sự kiện.')
                }
              >
                <RotateCcw className="h-3 w-3" />
                <span>Khôi phục</span>
              </Button>
              {isAdmin && (
                <Button size="xs" variant="danger" onClick={() => setConfirmPermanentBulk(true)}>
                  <Trash2 className="h-3 w-3" />
                  <span>Xóa vĩnh viễn</span>
                </Button>
              )}
            </>
          ) : (
            <>
              <Button
                size="xs"
                variant="success"
                onClick={() => runActionWithOptimisticUndo(selectedIds, 'ack')}
              >
                An toàn
              </Button>
              <Button
                size="xs"
                variant="secondary"
                onClick={() => runActionWithOptimisticUndo(selectedIds, 'star')}
              >
                Lưu sao
              </Button>
              <Button
                size="xs"
                variant="secondary"
                onClick={() => runActionWithOptimisticUndo(selectedIds, 'false_positive')}
              >
                Báo nhầm
              </Button>
              <Button
                size="xs"
                variant="danger"
                onClick={() =>
                  runActionWithOptimisticUndo(
                    selectedIds,
                    'soft_delete',
                    `Đã chuyển ${selectedIds.length} sự kiện vào Thùng rác (lưu 7 ngày).`
                  )
                }
              >
                <Trash2 className="h-3 w-3" />
                <span>Thùng rác</span>
              </Button>
            </>
          )}
        </div>
      </div>

      {/* Mobile Bottom Sheet for Advanced Filters */}
      {filterSheetOpen && (
        <Modal
          title="Bộ lọc nâng cao & Xuất dữ liệu"
          onClose={() => setFilterSheetOpen(false)}
          maxWidth="max-w-md"
        >
          <div className="space-y-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-muted">Camera</label>
              <select
                value={cameraId}
                onChange={(e) => setCameraId(e.target.value)}
                className="min-h-[40px] w-full rounded-xl border border-line bg-surface px-3 text-xs text-ink"
              >
                <option value="">Tất cả camera</option>
                {cameras.map((cam) => (
                  <option key={cam.id} value={cam.id}>
                    {cam.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-muted">Mức độ</label>
              <select
                value={alertLevel}
                onChange={(e) => setAlertLevel(e.target.value)}
                className="min-h-[40px] w-full rounded-xl border border-line bg-surface px-3 text-xs text-ink"
              >
                <option value="">Tất cả</option>
                <option value="RED">RED</option>
                <option value="YELLOW">YELLOW</option>
                <option value="GREEN">GREEN</option>
              </select>
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="mb-1 block text-xs font-medium text-muted">Từ ngày</label>
                <input
                  type="date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="min-h-[40px] w-full rounded-xl border border-line bg-surface px-2.5 text-xs text-ink tabular-nums"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-muted">Đến ngày</label>
                <input
                  type="date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  className="min-h-[40px] w-full rounded-xl border border-line bg-surface px-2.5 text-xs text-ink tabular-nums"
                />
              </div>
            </div>

            <div className="flex flex-wrap gap-2 border-t border-line pt-3">
              <a
                href={api.exportEventsCsvUrl({ cameraId, alertLevel, startDate, endDate })}
                className="inline-flex min-h-[38px] flex-1 items-center justify-center gap-1.5 rounded-xl border border-line bg-surface px-3 text-xs font-medium text-ink"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Tải CSV</span>
              </a>
              <Button
                size="sm"
                variant="secondary"
                className="flex-1"
                onClick={() => {
                  setFilterSheetOpen(false);
                  window.print();
                }}
              >
                <Printer className="h-3.5 w-3.5" />
                <span>In / PDF</span>
              </Button>
            </div>

            <div className="flex gap-2 pt-1">
              <Button
                variant="secondary"
                className="flex-1"
                onClick={() => {
                  setCameraId('');
                  setAlertLevel('');
                  setStartDate('');
                  setEndDate('');
                }}
              >
                Đặt lại
              </Button>
              <Button className="flex-1" onClick={() => setFilterSheetOpen(false)}>
                Áp dụng
              </Button>
            </div>
          </div>
        </Modal>
      )}

      {/* Interactive Zoom / Pan / Pinch / Before-After Lightbox */}
      <ImageLightbox
        event={selectedEvent}
        pair={getPairImages(selectedEvent)}
        hasPrev={lightboxIdx > 0}
        hasNext={lightboxIdx >= 0 && lightboxIdx < events.length - 1}
        onPrev={() => {
          setLightboxIdx((i) => Math.max(0, i - 1));
          setBurstIdx(0);
        }}
        onNext={() => {
          setLightboxIdx((i) => Math.min(events.length - 1, i + 1));
          setBurstIdx(0);
        }}
        onClose={() => setLightboxIdx(-1)}
        burstIdx={burstIdx}
        onSelectBurst={setBurstIdx}
        isAdmin={isAdmin}
        evidenceZipUrl={selectedEvent ? api.eventEvidenceZipUrl(selectedEvent.id) : '#'}
        onEnrollFace={() => selectedEvent && openEnrollModal(selectedEvent)}
        onShortcutAction={(key) => {
          if (!selectedEvent) return;
          if (key === 'a') {
            runActionWithOptimisticUndo([selectedEvent.id], 'ack', 'Đã đánh dấu An toàn.');
          } else if (key === 's') {
            runActionWithOptimisticUndo(
              [selectedEvent.id],
              selectedEvent.is_starred ? 'unstar' : 'star',
              selectedEvent.is_starred ? 'Đã bỏ sao.' : 'Đã gắn sao quan trọng.'
            );
          } else if (key === 'f') {
            runActionWithOptimisticUndo([selectedEvent.id], 'false_positive', 'Đã đánh dấu Báo nhầm.');
          }
        }}
      />

      {/* Active Learning Face Enrollment Modal */}
      {enrollEvent && (
        <Modal
          title={`Học chủ động khuôn mặt từ Sự kiện #${enrollEvent.id}`}
          subtitle="Hệ thống sẽ tự kiểm tra điểm chất lượng khuôn mặt và trích xuất vector TTA."
          onClose={() => setEnrollEvent(null)}
          maxWidth="max-w-md"
        >
          <form onSubmit={handleConfirmEnroll} className="space-y-3.5">
            <div>
              <label className="mb-1 block text-xs font-medium text-muted">
                Thêm mẫu vào thành viên có sẵn:
              </label>
              <select
                value={enrollFaceId}
                onChange={(e) => setEnrollFaceId(e.target.value)}
                className="w-full rounded-lg border border-line bg-elevated px-3 py-2 text-xs text-ink"
              >
                <option value="">-- Tạo thành viên mới bên dưới --</option>
                {knownFaces.map((kf) => (
                  <option key={kf.id} value={kf.id}>
                    {kf.name} ({kf.trust_level} • {kf.sample_count} mẫu)
                  </option>
                ))}
              </select>
            </div>

            {!enrollFaceId && (
              <>
                <div>
                  <label className="mb-1 block text-xs font-medium text-muted">
                    Tên thành viên mới *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="VD: Bố / Minh"
                    value={enrollNewName}
                    onChange={(e) => setEnrollNewName(e.target.value)}
                    className="w-full rounded-lg border border-line bg-elevated px-3 py-2 text-xs text-ink"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-muted">Nhãn tin cậy</label>
                  <select
                    value={enrollTrust}
                    onChange={(e) => setEnrollTrust(e.target.value)}
                    className="w-full rounded-lg border border-line bg-elevated px-3 py-2 text-xs text-ink"
                  >
                    <option value="GREEN">GREEN — Người nhà</option>
                    <option value="YELLOW">YELLOW — Khách quen</option>
                  </select>
                </div>
              </>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="secondary" onClick={() => setEnrollEvent(null)}>
                Hủy
              </Button>
              <Button type="submit" disabled={enrolling}>
                {enrolling ? 'Đang kiểm tra & lưu...' : 'Trích xuất & Lưu mặt'}
              </Button>
            </div>
          </form>
        </Modal>
      )}

      <ConfirmDialog
        open={confirmPermanentBulk}
        title="Xóa vĩnh viễn sự kiện?"
        message={`Xóa vĩnh viễn ${selectedIds.length} sự kiện cùng ảnh gốc và ảnh AI? Thao tác này không thể hoàn tác.`}
        confirmLabel="Xóa vĩnh viễn"
        danger
        onConfirm={() => runPermanentDelete(selectedIds)}
        onCancel={() => setConfirmPermanentBulk(false)}
      />
    </section>
  );
}
