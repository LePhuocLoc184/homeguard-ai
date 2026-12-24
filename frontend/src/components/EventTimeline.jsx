import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import {
  RefreshCw,
  X,
  CheckCircle2,
  Star,
  AlertOctagon,
  Download,
  ChevronLeft,
  ChevronRight,
  Trash2,
  UserPlus,
  SlidersHorizontal,
  Ban,
  ChevronDown,
  Search,
  RotateCcw,
  Printer,
} from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import Modal from './ui/Modal';
import Skeleton from './ui/Skeleton';
import EmptyState from './ui/EmptyState';
import ConfirmDialog from './ui/ConfirmDialog';
import {
  formatDateTimeVN,
  formatTimeVN,
  getDateGroupLabelVN,
} from '../utils/datetime';

const LEVEL_TONE = { GREEN: 'green', YELLOW: 'yellow', RED: 'red' };
const FILTER_STORAGE_KEY = 'hg_timeline_filters_v6';

export default function EventTimeline({
  cameras,
  refreshToken,
  initialCameraId = '',
  initialHour = null,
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
  const [expandedTechIds, setExpandedTechIds] = useState({});
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);

  const [lightboxIdx, setLightboxIdx] = useState(-1);
  const [sliderPos, setSliderPos] = useState(85);
  const [burstIdx, setBurstIdx] = useState(0);
  const [confirmPermanentBulk, setConfirmPermanentBulk] = useState(false);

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

  useEffect(() => {
    loadEvents();
    return () => abortRef.current?.abort();
  }, [loadEvents, refreshToken]);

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

  useEffect(() => {
    if (lightboxIdx < 0 || !selectedEvent) return undefined;
    const onKey = (e) => {
      if (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target?.tagName)) return;
      if (e.key === 'Escape') setLightboxIdx(-1);
      else if (e.key === 'ArrowRight' && lightboxIdx < events.length - 1) {
        setLightboxIdx((i) => i + 1);
        setBurstIdx(0);
      } else if (e.key === 'ArrowLeft' && lightboxIdx > 0) {
        setLightboxIdx((i) => i - 1);
        setBurstIdx(0);
      } else if (e.key === ' ') {
        e.preventDefault();
        setSliderPos((p) => (p > 50 ? 0 : 100));
      } else if (e.key.toLowerCase() === 'a') {
        runActionWithOptimisticUndo([selectedEvent.id], 'ack', 'Đã đánh dấu An toàn.');
      } else if (e.key.toLowerCase() === 's') {
        runActionWithOptimisticUndo(
          [selectedEvent.id],
          selectedEvent.is_starred ? 'unstar' : 'star',
          selectedEvent.is_starred ? 'Đã bỏ sao.' : 'Đã gắn sao quan trọng.'
        );
      } else if (e.key.toLowerCase() === 'f') {
        runActionWithOptimisticUndo([selectedEvent.id], 'false_positive', 'Đã đánh dấu Báo nhầm.');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [lightboxIdx, events.length, selectedEvent, runActionWithOptimisticUndo]);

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
        <p className="text-xs text-slate-600">
          Xuất lúc: {formatDateTimeVN(new Date())} • Tổng cộng {total} sự kiện
        </p>
      </div>

      {/* Search & Filter Toolbar */}
      <Card className="no-print space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="flex flex-1 flex-wrap items-end gap-2.5">
            <div className="min-w-[200px] flex-1 max-w-sm">
              <label className="mb-1 block text-[11px] text-muted">
                Tìm toàn văn (mô tả AI, camera, tên người, biển số)
              </label>
              <div className="relative">
                <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-muted" />
                <input
                  type="text"
                  placeholder="VD: shipper, Cổng trước, 59A..."
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  className="w-full rounded-lg border border-line bg-elevated pl-8 pr-7 py-1.5 text-xs text-ink"
                />
                {searchInput && (
                  <button
                    type="button"
                    onClick={() => setSearchInput('')}
                    className="absolute right-2 top-2 text-muted hover:text-ink"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-muted">Camera</label>
              <select
                value={cameraId}
                onChange={(e) => setCameraId(e.target.value)}
                className="rounded-lg border border-line bg-elevated px-3 py-1.5 text-xs text-ink"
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
                className="rounded-lg border border-line bg-elevated px-3 py-1.5 text-xs text-ink"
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
                className="rounded-lg border border-line bg-elevated px-2.5 py-1.5 text-xs text-ink tabular-nums"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-muted">Đến ngày</label>
              <input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="rounded-lg border border-line bg-elevated px-2.5 py-1.5 text-xs text-ink tabular-nums"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" size="sm" onClick={() => window.print()}>
              <Printer className="h-3.5 w-3.5" />
              <span>In / Xuất PDF</span>
            </Button>

            <a
              href={api.exportEventsCsvUrl({ cameraId, alertLevel, startDate, endDate })}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-elevated px-3 py-1.5 text-xs font-medium text-ink hover:bg-slate-800/20"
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

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <div className="flex flex-wrap gap-1.5">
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
                className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                  quickFilter === val
                    ? val === 'trash'
                      ? 'bg-rose-600 text-white'
                      : 'bg-indigo-600 text-white'
                    : 'border border-line bg-elevated text-muted hover:text-ink'
                }`}
              >
                {label}
              </button>
            ))}

            {hourFilter !== null && hourFilter !== undefined && (
              <button
                type="button"
                onClick={() => setHourFilter(null)}
                className="inline-flex items-center gap-1 rounded-full border border-indigo-500/40 bg-indigo-500/15 px-3 py-1 text-xs font-medium text-indigo-300"
              >
                <span>Khung {hourFilter}:00–{hourFilter}:59 hôm nay</span>
                <X className="h-3 w-3" />
              </button>
            )}
          </div>

          {selectedIds.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-muted tabular-nums">Đã chọn {selectedIds.length}:</span>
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
                    <span>Bỏ vào thùng rác</span>
                  </Button>
                </>
              )}
            </div>
          )}
        </div>
      </Card>

      {/* Story Feed Timeline */}
      {loading ? (
        <div className="space-y-3">
          <Skeleton className="h-32 w-full" />
          <Skeleton className="h-32 w-full" />
          <Skeleton className="h-32 w-full" />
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
              <div className="sticky top-14 z-10 -mx-1 bg-canvas/90 px-2 py-1.5 backdrop-blur">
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
                      className="print-card flex flex-col gap-4 p-3.5 sm:flex-row sm:items-start transition hover:border-slate-600"
                    >
                      {/* Thumbnail preview */}
                      <div
                        onClick={() => {
                          setLightboxIdx(idx);
                          setBurstIdx(0);
                          setSliderPos(85);
                        }}
                        className="relative aspect-video w-full shrink-0 cursor-pointer overflow-hidden rounded-xl bg-black sm:w-64"
                      >
                        <img
                          src={ev.thumbnail_url || ev.annotated_image_url}
                          alt={`Event ${ev.id}`}
                          loading="lazy"
                          decoding="async"
                          className="h-full w-full object-cover"
                        />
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
                                {isAdmin && ev.person_count > 0 && (
                                  <Button
                                    size="xs"
                                    variant="secondary"
                                    onClick={() => openEnrollModal(ev)}
                                  >
                                    <UserPlus className="h-3.5 w-3.5 text-sky-400" />
                                    <span>Thêm mặt</span>
                                  </Button>
                                )}
                                {isAdmin && ev.suggested_ignore_zone && (
                                  <Button
                                    size="xs"
                                    variant="secondary"
                                    onClick={() => handleApplyIgnoreZone(ev)}
                                  >
                                    <Ban className="h-3.5 w-3.5 text-amber-400" />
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
                              </div>
                            )}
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

      {/* Lightbox with Before/After Slider + Keyboard Shortcuts (A/S/F/Space/←/→/Esc) */}
      {selectedEvent && (() => {
        const pair = getPairImages(selectedEvent);
        return (
          <div
            className="no-print fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4 backdrop-blur-sm"
            onClick={() => setLightboxIdx(-1)}
          >
            <div
              className="max-h-[94vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-line bg-surface p-5 space-y-4"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-base font-bold text-ink">
                      {selectedEvent.camera_name} (#{selectedEvent.id})
                    </h3>
                    <Badge tone={LEVEL_TONE[selectedEvent.alert_level] || 'green'}>
                      {selectedEvent.fall_detected ? '⚠️ TÉ NGÃ' : selectedEvent.alert_level}
                    </Badge>
                    {selectedEvent.enhanced_applied && (
                      <Badge tone="indigo">Đã tăng sáng đêm</Badge>
                    )}
                  </div>
                  <p className="text-xs text-muted tabular-nums">
                    {formatDateTimeVN(selectedEvent.created_at)} • Phím tắt: ←/→ chuyển • Space so sánh • A an toàn • S sao • F báo nhầm
                  </p>
                </div>

                <div className="flex items-center gap-1.5">
                  <Button
                    size="xs"
                    variant="secondary"
                    disabled={lightboxIdx <= 0}
                    onClick={() => {
                      setLightboxIdx((i) => i - 1);
                      setBurstIdx(0);
                    }}
                  >
                    <ChevronLeft className="h-4 w-4" />
                  </Button>
                  <Button
                    size="xs"
                    variant="secondary"
                    disabled={lightboxIdx >= events.length - 1}
                    onClick={() => {
                      setLightboxIdx((i) => i + 1);
                      setBurstIdx(0);
                    }}
                  >
                    <ChevronRight className="h-4 w-4" />
                  </Button>
                  <button
                    type="button"
                    onClick={() => setLightboxIdx(-1)}
                    className="rounded-lg p-1.5 text-muted hover:text-ink"
                  >
                    <X className="h-5 w-5" />
                  </button>
                </div>
              </div>

              <div className="relative aspect-video w-full overflow-hidden rounded-xl border border-line bg-black select-none">
                <img
                  src={pair.raw}
                  alt="Ảnh gốc"
                  className="absolute inset-0 h-full w-full object-contain"
                />
                <img
                  src={pair.ann}
                  alt="Ảnh AI"
                  className="absolute inset-0 h-full w-full object-contain"
                  style={{ clipPath: `inset(0 ${100 - sliderPos}% 0 0)` }}
                />
                <div
                  className="pointer-events-none absolute inset-y-0 w-0.5 bg-sky-400 shadow-[0_0_8px_#38bdf8]"
                  style={{ left: `${sliderPos}%` }}
                />
                <span className="absolute left-3 bottom-3 rounded bg-black/70 px-2 py-0.5 text-[11px] text-sky-300">
                  Ảnh AI / Zone
                </span>
                <span className="absolute right-3 bottom-3 rounded bg-black/70 px-2 py-0.5 text-[11px] text-slate-300">
                  Ảnh gốc
                </span>
              </div>

              <div className="flex items-center gap-3 text-xs">
                <span className="text-muted">Ảnh gốc</span>
                <input
                  type="range"
                  min="0"
                  max="100"
                  value={sliderPos}
                  onChange={(e) => setSliderPos(Number(e.target.value))}
                  className="flex-1 accent-sky-500"
                />
                <span className="text-muted">Ảnh AI</span>
              </div>

              {selectedEvent.burst_frames?.length > 1 && (
                <div className="flex gap-2 overflow-x-auto pb-1">
                  {selectedEvent.burst_frames.map((fr, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => setBurstIdx(i)}
                      className={`shrink-0 overflow-hidden rounded-lg border-2 ${
                        burstIdx === i ? 'border-sky-500' : 'border-transparent opacity-65'
                      }`}
                    >
                      <img
                        src={fr.thumbnail_url || fr.annotated_image_url}
                        alt={`Khung ${i + 1}`}
                        className="h-14 w-24 object-cover"
                      />
                    </button>
                  ))}
                </div>
              )}

              {selectedEvent.vehicle_crop_url && (
                <div className="flex items-center gap-3 rounded-xl border border-line bg-elevated p-3 text-xs">
                  <img
                    src={selectedEvent.vehicle_crop_url}
                    alt="Vehicle crop"
                    className="h-16 w-28 rounded-lg object-cover bg-black"
                  />
                  <div>
                    <div className="font-semibold text-ink">
                      Phương tiện phát hiện {selectedEvent.plate_hint ? `• ${selectedEvent.plate_hint}` : ''}
                    </div>
                    <div className="text-muted">
                      {selectedEvent.vehicle_info_vi || 'Ảnh cắt phóng to phương tiện để đối chiếu.'}
                    </div>
                  </div>
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
                <div className="flex flex-wrap gap-2">
                  <a
                    href={api.eventEvidenceZipUrl(selectedEvent.id)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-elevated px-3 py-1.5 text-xs font-medium text-ink hover:bg-slate-800/20"
                  >
                    <Download className="h-3.5 w-3.5" />
                    <span>Tải gói bằng chứng (.zip)</span>
                  </a>
                  {isAdmin && selectedEvent.person_count > 0 && (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => openEnrollModal(selectedEvent)}
                    >
                      <UserPlus className="h-3.5 w-3.5 text-sky-400" />
                      <span>Thêm mặt này vào danh bạ</span>
                    </Button>
                  )}
                </div>

                <Button size="sm" variant="secondary" onClick={() => setLightboxIdx(-1)}>
                  Đóng
                </Button>
              </div>
            </div>
          </div>
        );
      })()}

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
