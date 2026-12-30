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
} from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import Modal from './ui/Modal';
import { EventCardSkeleton } from './ui/Skeleton';
import EmptyState from './ui/EmptyState';
import ConfirmDialog from './ui/ConfirmDialog';
import ImageLightbox from './ui/ImageLightbox';
import SegmentedControl from './ui/SegmentedControl';
import {
  formatDateTimeVN,
  formatTimeVN,
  getDateGroupLabelVN,
} from '../utils/datetime';

const VIEW_TABS = [
  { id: 'list', label: 'Danh sách đơn' },
  { id: 'incidents', label: 'Theo sự cố (Đa cam)' },
];

const LEVEL_TONE = { GREEN: 'green', YELLOW: 'yellow', RED: 'red' };
const FILTER_STORAGE_KEY = 'hg_timeline_filters_v6';

export default function EventTimeline({
  cameras,
  refreshToken,
  initialCameraId = '',
  initialHour = null,
  initialEventId = null,
  isAdmin = true,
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

  const [cameraId, setCameraId] = useState(initialCameraId || savedFilters.cameraId || '');
  const [alertLevel, setAlertLevel] = useState(savedFilters.alertLevel || '');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [hourFilter, setHourFilter] = useState(initialHour);
  const [quickFilter, setQuickFilter] = useState(savedFilters.quickFilter || '');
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
  const [confirmPermanentBulk, setConfirmPermanentBulk] = useState(false);
  const [brokenImgIds, setBrokenImgIds] = useState({});

  // Active Learning Face Enrollment Modal
  const [enrollEvent, setEnrollEvent] = useState(null);
  const [knownFaces, setKnownFaces] = useState([]);
  const [enrollFaceId, setEnrollFaceId] = useState('');
  const [enrollNewName, setEnrollNewName] = useState('');
  const [enrollTrust, setEnrollTrust] = useState('GREEN');
  const [enrolling, setEnrolling] = useState(false);

  const abortRef = useRef(null);

  useEffect(() => {
    if (initialCameraId !== undefined && initialCameraId !== '') setCameraId(initialCameraId);
  }, [initialCameraId]);

  useEffect(() => {
    if (initialHour !== undefined && initialHour !== null) setHourFilter(initialHour);
  }, [initialHour]);

  useEffect(() => {
    if (!initialEventId || !events.length) return;
    const matchIdx = events.findIndex((e) => Number(e.id) === Number(initialEventId));
    if (matchIdx >= 0) {
      setLightboxIdx(matchIdx);
    }
  }, [initialEventId, events]);

  // 250ms search debounce
  useEffect(() => {
    const t = setTimeout(() => setDebouncedQuery(searchInput.trim()), 250);
    return () => clearTimeout(t);
  }, [searchInput]);

  useEffect(() => {
    try {
      localStorage.setItem(
        FILTER_STORAGE_KEY,
        JSON.stringify({ cameraId, alertLevel, quickFilter })
      );
    } catch {
      // ignore storage quota errors
    }
  }, [cameraId, alertLevel, quickFilter]);

  const buildFilterArgs = useCallback(
    () => ({
      cameraId: cameraId || undefined,
      alertLevel: alertLevel || undefined,
      startDate: startDate || undefined,
      endDate: endDate || undefined,
      q: debouncedQuery || undefined,
      hour: hourFilter !== null && hourFilter !== undefined ? hourFilter : undefined,
      unacknowledgedOnly: quickFilter === 'unack',
      starredOnly: quickFilter === 'starred',
      falsePositiveOnly: quickFilter === 'fp',
      fallOnly: quickFilter === 'fall',
      onlyDeleted: quickFilter === 'trash',
      limit: 40,
    }),
    [cameraId, alertLevel, startDate, endDate, debouncedQuery, hourFilter, quickFilter]
  );

  const loadEvents = useCallback(async () => {
    if (abortRef.current) abortRef.current.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setLoading(true);
    try {
      const data = await api.listEvents({ ...buildFilterArgs(), signal: ctrl.signal });
      setEvents(data.items || []);
      setTotal(data.total || 0);
      setNextCursor(data.next_cursor || null);
      setHasMore(Boolean(data.has_more));
      setSelectedIds([]);
    } catch (err) {
      if (err.name !== 'AbortError' && onToast) onToast('error', err.message);
    } finally {
      if (!ctrl.signal.aborted) setLoading(false);
    }
  }, [buildFilterArgs, onToast]);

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
                    await loadEvents();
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
      await loadEvents();
      if (onDataMutated) onDataMutated();
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  const selectedEvent = lightboxIdx >= 0 ? events[lightboxIdx] || null : null;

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
      await loadEvents();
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
      await loadEvents();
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

  return (
    <section className="space-y-4">
      {/* Print Header */}
      <div className="hidden print:block border-b pb-3 mb-4">
        <h2 className="text-xl font-bold">Báo cáo Sự cố An ninh — HomeGuard AI</h2>
        <p className="text-xs text-muted">
          Xuất lúc: {formatDateTimeVN(new Date())} • Tổng cộng {total} sự kiện
        </p>
      </div>

      {/* Search & Filter Toolbar */}
      <Card className="no-print space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-2.5">
          <div className="flex min-w-0 flex-1 flex-wrap items-end gap-2.5">
            <div className="min-w-0 w-full sm:min-w-[200px] sm:flex-1 sm:max-w-sm">
              <label className="mb-1 block text-[11px] text-muted">
                Tìm toàn văn (mô tả AI, camera, tên người, biển số)
              </label>
              <div className="relative">
                <Search className="absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" />
                <input
                  type="text"
                  placeholder="VD: shipper, Cổng trước, 59A..."
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  className="min-h-[42px] sm:min-h-[36px] w-full rounded-xl border border-line bg-elevated pl-9 pr-9 py-1.5 text-xs text-ink"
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
            </div>

            {/* Desktop inline filters */}
            <div className="hidden md:flex flex-wrap items-end gap-2.5">
              <div>
                <label className="mb-1 block text-[11px] text-muted">Camera</label>
                <select
                  value={cameraId}
                  onChange={(e) => setCameraId(e.target.value)}
                  className="min-h-[36px] rounded-xl border border-line bg-elevated px-3 py-1.5 text-xs text-ink"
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
                <label className="mb-1 block text-[11px] text-muted">Mức độ</label>
                <select
                  value={alertLevel}
                  onChange={(e) => setAlertLevel(e.target.value)}
                  className="min-h-[36px] rounded-xl border border-line bg-elevated px-3 py-1.5 text-xs text-ink"
                >
                  <option value="">Tất cả</option>
                  <option value="RED">RED</option>
                  <option value="YELLOW">YELLOW</option>
                  <option value="GREEN">GREEN</option>
                </select>
              </div>

              <div>
                <label className="mb-1 block text-[11px] text-muted">Từ ngày</label>
                <input
                  type="date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="min-h-[36px] rounded-xl border border-line bg-elevated px-2.5 py-1.5 text-xs text-ink tabular-nums"
                />
              </div>

              <div>
                <label className="mb-1 block text-[11px] text-muted">Đến ngày</label>
                <input
                  type="date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  className="min-h-[36px] rounded-xl border border-line bg-elevated px-2.5 py-1.5 text-xs text-ink tabular-nums"
                />
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <Button
              variant={cameraId || alertLevel || startDate || endDate ? 'primary' : 'secondary'}
              size="sm"
              className="md:hidden"
              onClick={() => setFilterSheetOpen(true)}
            >
              <Filter className="h-3.5 w-3.5" />
              <span>Bộ lọc</span>
            </Button>

            <Button variant="secondary" size="sm" className="hidden sm:inline-flex" onClick={() => window.print()}>
              <Printer className="h-3.5 w-3.5" />
              <span>In / Xuất PDF</span>
            </Button>

            <a
              href={api.exportEventsCsvUrl({ cameraId, alertLevel, startDate, endDate })}
              className="hidden sm:inline-flex min-h-[36px] items-center gap-1.5 rounded-[10px] border border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-subtle"
            >
              <Download className="h-3.5 w-3.5" />
              <span>CSV</span>
            </a>

            <Button variant="secondary" size="sm" onClick={loadEvents} disabled={loading}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              <span className="tabular-nums">({total})</span>
            </Button>
          </div>
        </div>

        <div className="touch-scroll-x flex items-center gap-1.5 overflow-x-auto pt-1 sm:flex-wrap">
          {[
            ['', 'Tất cả'],
            ['unack', 'Chưa xử lý'],
            ['starred', '⭐ Đã lưu sao'],
            ['fp', 'Báo nhầm'],
            ['fall', '⚠️ Té ngã'],
            ['trash', '🗑️ Thùng rác'],
          ].map(([val, label]) => (
            <button
              key={val}
              type="button"
              onClick={() => setQuickFilter(val)}
              className={`min-h-[36px] sm:min-h-[30px] shrink-0 whitespace-nowrap rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                quickFilter === val
                  ? val === 'trash'
                    ? 'border border-[#E95D3A]/50 bg-[#FEF2F2] text-[#991B1B] dark:bg-[#E95D3A]/20 dark:text-[#FCA5A5]'
                    : 'bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)]'
                  : 'border border-line bg-surface text-muted hover:border-strong hover:text-ink'
              }`}
            >
              {label}
            </button>
          ))}

          {hourFilter !== null && hourFilter !== undefined && (
            <button
              type="button"
              onClick={() => setHourFilter(null)}
              className="inline-flex min-h-[36px] sm:min-h-[30px] shrink-0 whitespace-nowrap items-center gap-1 rounded-full border border-strong bg-elevated px-3 py-1 text-xs font-medium text-ink"
            >
              <span>Khung {hourFilter}:00–{hourFilter}:59 hôm nay</span>
              <X className="h-3 w-3" />
            </button>
          )}
        </div>

        <div className="pt-1 border-t border-line flex flex-wrap items-center justify-between gap-2">
          <SegmentedControl
            options={VIEW_TABS}
            value={viewMode}
            onChange={setViewMode}
            scrollable
            className="w-full sm:w-auto sm:max-w-sm"
          />
          {viewMode === 'incidents' && (
            <Button variant="secondary" size="xs" onClick={loadIncidents} disabled={loadingIncidents}>
              <RefreshCw className={`h-3 w-3 ${loadingIncidents ? 'animate-spin' : ''}`} />
              <span>Làm mới sự cố ({incidents.length})</span>
            </Button>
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
      ) : groupedEvents.length === 0 ? (
        <EmptyState
          icon={SlidersHorizontal}
          title={quickFilter === 'trash' ? 'Thùng rác đang trống' : 'Chưa có sự kiện nào khớp bộ lọc'}
          description={
            quickFilter === 'trash'
              ? 'Sự kiện bị xóa sẽ nằm tại đây 7 ngày để bạn khôi phục nếu xóa nhầm.'
              : 'Hãy thử đổi từ khóa tìm kiếm, bỏ bộ lọc ngày/giờ hoặc gửi ảnh từ Simulator.'
          }
          action={
            (quickFilter || searchInput || hourFilter !== null) && (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  setQuickFilter('');
                  setSearchInput('');
                  setHourFilter(null);
                }}
              >
                Xóa toàn bộ bộ lọc
              </Button>
            )
          }
        />
      ) : (
        <div className="space-y-6">
          {groupedEvents.map((group) => (
            <div key={group.label} className="space-y-3">
              <div className="sticky top-[calc(3.5rem+env(safe-area-inset-top))] sm:top-[60px] z-10 -mx-1 bg-canvas/90 px-2 py-1.5 backdrop-blur">
                <span className="text-xs font-bold uppercase tracking-wider text-muted">
                  {group.label} ({group.items.length})
                </span>
              </div>

              <div className="space-y-3">
                {group.items.map(({ ev, idx }) => {
                  const techOpen = Boolean(expandedTechIds[ev.id]);
                  const faceNames = (ev.matched_faces || []).map((f) => f.name).filter(Boolean);

                  return (
                    <Card
                      key={ev.id}
                      className="print-card flex flex-col gap-4 p-3.5 sm:flex-row sm:items-start transition-colors hover:border-strong"
                    >
                      {/* Thumbnail preview */}
                      <div
                        onClick={() => {
                          setLightboxIdx(idx);
                          setBurstIdx(0);
                        }}
                        className="group relative aspect-video w-full shrink-0 cursor-pointer overflow-hidden rounded-xl bg-[#0B0B0D] sm:w-64"
                      >
                        {(ev.thumbnail_url || ev.annotated_image_url) && !brokenImgIds[ev.id] ? (
                          <img
                            src={ev.thumbnail_url || ev.annotated_image_url}
                            alt={`Event ${ev.id}`}
                            loading="lazy"
                            decoding="async"
                            onError={() => setBrokenImgIds((p) => ({ ...p, [ev.id]: true }))}
                            className="h-full w-full object-cover transition-transform duration-300 ease-out-expo group-hover:scale-[1.03]"
                          />
                        ) : (
                          <div className="flex h-full w-full flex-col items-center justify-center gap-1 bg-subtle text-muted">
                            <VideoOff className="h-5 w-5 opacity-70" />
                            <span className="text-[11px]">Không có ảnh</span>
                          </div>
                        )}
                        <div className="absolute left-2 top-2 flex flex-wrap gap-1">
                          <Badge tone={LEVEL_TONE[ev.alert_level] || 'green'}>
                            {ev.fall_detected ? 'TÉ NGÃ' : ev.alert_level}
                          </Badge>
                          {ev.burst_frames?.length > 1 && (
                            <Badge tone="indigo" className="tabular-nums">
                              Burst {ev.burst_frames.length}
                            </Badge>
                          )}
                          {ev.package_detected && <Badge tone="indigo">📦 Hàng giao</Badge>}
                          {ev.loitering_detected && <Badge tone="red">Lảng vảng</Badge>}
                          {(ev.crossed_in > 0 || ev.crossed_out > 0) && (
                            <Badge tone="indigo" className="tabular-nums">
                              Vạch:{ev.crossed_in > 0 ? ` Vào ${ev.crossed_in}` : ''}
                              {ev.crossed_out > 0 ? ` Ra ${ev.crossed_out}` : ''}
                            </Badge>
                          )}
                          {(ev.suspicious_flags || []).includes('package_missing') && (
                            <Badge tone="red">MẤT KIỆN HÀNG</Badge>
                          )}
                          {(ev.suspicious_flags || []).some((fl) => fl.startsWith('tamper_')) && (
                            <Badge tone="red">
                              {(ev.suspicious_flags || []).includes('tamper_occluded')
                                ? 'Che ống kính'
                                : (ev.suspicious_flags || []).includes('tamper_blur')
                                  ? 'Mờ ống kính'
                                  : 'Lệch góc cam'}
                            </Badge>
                          )}
                        </div>
                        <input
                          type="checkbox"
                          checked={selectedIds.includes(ev.id)}
                          onClick={(e) => e.stopPropagation()}
                          onChange={() => toggleSelect(ev.id)}
                          className="no-print absolute bottom-2 left-2 h-4 w-4 rounded"
                        />
                      </div>

                      <div className="min-w-0 flex-1 space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2 text-xs">
                            <span className="font-semibold text-ink">
                              {ev.camera_name || ev.camera_id}
                            </span>
                            <span className="text-muted tabular-nums">
                              {formatTimeVN(ev.created_at)}
                            </span>
                            {faceNames.length > 0 ? (
                              <Badge tone="green">{faceNames.join(', ')}</Badge>
                            ) : ev.person_count > 0 ? (
                              <Badge tone="red">{ev.person_count} người (Chưa rõ)</Badge>
                            ) : null}
                            {ev.risk_score !== null && ev.risk_score !== undefined && (
                              <Badge
                                tone={ev.risk_score >= 70 ? 'red' : ev.risk_score >= 40 ? 'yellow' : 'green'}
                                className="tabular-nums"
                              >
                                Risk {ev.risk_score}/100
                              </Badge>
                            )}
                            {ev.behavior_tag && BEHAVIOR_LABELS[ev.behavior_tag] && (
                              <Badge tone="neutral">{BEHAVIOR_LABELS[ev.behavior_tag]}</Badge>
                            )}
                            {(ev.reid_match_camera || ev.reid_matched_camera) && ev.reid_match_score >= 0.72 && (
                              <Badge tone="indigo" className="tabular-nums">
                                🔗 Khả năng cùng đối tượng với {ev.reid_match_camera || ev.reid_matched_camera} ({Math.round(ev.reid_match_score * 100)}%)
                              </Badge>
                            )}
                            {ev.plate_hint && <Badge tone="yellow">🚗 {ev.plate_hint}</Badge>}
                          </div>

                          <div className="flex items-center gap-1">
                            {ev.is_starred && <Badge tone="yellow">⭐ Đã lưu</Badge>}
                            {ev.is_false_positive && <Badge tone="neutral">Báo nhầm</Badge>}
                            {ev.acknowledged && <Badge tone="green">Đã xem</Badge>}
                          </div>
                        </div>

                        <p className="text-sm font-semibold text-ink leading-snug">
                          {ev.ai_description ||
                            (ev.person_count > 0
                              ? `Phát hiện ${ev.person_count} người trong chế độ ${ev.house_mode.toUpperCase()}.`
                              : 'Không phát hiện người trong vùng giám sát.')}
                        </p>
                        {ev.scene_reasoning_vi && (
                          <p className="text-xs text-muted leading-relaxed">
                            {ev.scene_reasoning_vi}
                          </p>
                        )}

                        <div className="no-print flex flex-wrap items-center justify-between gap-2 pt-1">
                          <div className="flex flex-wrap gap-1.5">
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
                                <Button
                                  size="xs"
                                  variant="secondary"
                                  onClick={() =>
                                    runActionWithOptimisticUndo(
                                      [ev.id],
                                      ev.is_false_positive ? 'clear_fp' : 'false_positive',
                                      ev.is_false_positive ? 'Đã bỏ nhãn Báo nhầm.' : 'Đã đánh dấu Báo nhầm.'
                                    )
                                  }
                                >
                                  <AlertOctagon className="h-3.5 w-3.5" />
                                  <span>{ev.is_false_positive ? 'Hủy báo nhầm' : 'Báo nhầm'}</span>
                                </Button>
                                <Button
                                  size="xs"
                                  variant="secondary"
                                  disabled={analyzingId === ev.id}
                                  onClick={() => handleManualAnalyzeAi(ev)}
                                  title="Gọi trực tiếp Vision LLM (model sâu nếu có) trên ảnh toàn cảnh + crop đối tượng"
                                >
                                  <Sparkles className={`h-3.5 w-3.5 ${analyzingId === ev.id ? 'animate-spin' : ''}`} />
                                  <span>{analyzingId === ev.id ? 'Đang soi AI...' : 'Phân tích sâu bằng AI'}</span>
                                </Button>
                                {isAdmin && ev.suggested_face_id && ev.suggested_face_name && (
                                  <Button
                                    size="xs"
                                    variant="primary"
                                    onClick={() => handleQuickSuggestEnroll(ev)}
                                    title={`Khuôn mặt rõ nét sát ngưỡng (${ev.suggested_face_score ?? ''}) — bấm để duyệt thêm mẫu`}
                                  >
                                    <UserPlus className="h-3.5 w-3.5" />
                                    <span>Thêm mẫu cho {ev.suggested_face_name}</span>
                                  </Button>
                                )}
                                {isAdmin && ev.person_count > 0 && (
                                  <Button
                                    size="xs"
                                    variant="secondary"
                                    onClick={() => openEnrollModal(ev)}
                                  >
                                    <UserPlus className="h-3.5 w-3.5 text-muted" />
                                    <span>Thêm mặt</span>
                                  </Button>
                                )}
                                {isAdmin && ev.suggested_ignore_zone && (
                                  <Button
                                    size="xs"
                                    variant="secondary"
                                    onClick={() => handleApplyIgnoreZone(ev)}
                                  >
                                    <Ban className="h-3.5 w-3.5 text-[#854D0E] dark:text-[#FACC15]" />
                                    <span>Tạo vùng bỏ qua</span>
                                  </Button>
                                )}
                                <Button
                                  size="xs"
                                  variant="ghost"
                                  onClick={() =>
                                    runActionWithOptimisticUndo(
                                      [ev.id],
                                      'soft_delete',
                                      'Đã chuyển sự kiện vào Thùng rác (7 ngày).'
                                    )
                                  }
                                  title="Chuyển vào Thùng rác"
                                >
                                  <Trash2 className="h-3.5 w-3.5 text-muted hover:text-rose-400" />
                                </Button>
                              </>
                            )}
                          </div>

                          <button
                            type="button"
                            onClick={() =>
                              setExpandedTechIds((p) => ({ ...p, [ev.id]: !p[ev.id] }))
                            }
                            className="inline-flex items-center gap-1 text-[11px] text-muted hover:text-ink"
                          >
                            <span>Chi tiết kỹ thuật</span>
                            <ChevronDown
                              className={`h-3.5 w-3.5 transition ${techOpen ? 'rotate-180' : ''}`}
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
