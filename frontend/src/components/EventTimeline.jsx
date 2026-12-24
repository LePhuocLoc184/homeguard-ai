import React, { useState, useEffect, useCallback, useMemo } from 'react';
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
} from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import Modal from './ui/Modal';
import Skeleton from './ui/Skeleton';
import EmptyState from './ui/EmptyState';
import ConfirmDialog from './ui/ConfirmDialog';

const LEVEL_TONE = { GREEN: 'green', YELLOW: 'yellow', RED: 'red' };
const FILTER_STORAGE_KEY = 'hg_timeline_filters_v5';

function getDateGroupLabel(isoStr) {
  const d = new Date(isoStr);
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);

  const dStr = d.toLocaleDateString('en-CA');
  if (dStr === today.toLocaleDateString('en-CA')) return 'Hôm nay';
  if (dStr === yesterday.toLocaleDateString('en-CA')) return 'Hôm qua';
  return d.toLocaleDateString('vi-VN', {
    weekday: 'long',
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  });
}

export default function EventTimeline({
  cameras,
  refreshToken,
  initialCameraId = '',
  isAdmin = true,
  onToast,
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
  const [cameraId, setCameraId] = useState(initialCameraId || savedFilters.cameraId || '');
  const [alertLevel, setAlertLevel] = useState(savedFilters.alertLevel || '');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [quickFilter, setQuickFilter] = useState(savedFilters.quickFilter || '');
  const [selectedIds, setSelectedIds] = useState([]);
  const [expandedTechIds, setExpandedTechIds] = useState({});
  const [loading, setLoading] = useState(true);

  // Lightbox & Interactive Before/After Slider
  const [lightboxIdx, setLightboxIdx] = useState(-1);
  const [sliderPos, setSliderPos] = useState(85); // 0=all Raw, 100=all Annotated
  const [burstIdx, setBurstIdx] = useState(0);
  const [confirmDeleteBulk, setConfirmDeleteBulk] = useState(false);

  // Active Learning Face Enrollment Modal
  const [enrollEvent, setEnrollEvent] = useState(null);
  const [knownFaces, setKnownFaces] = useState([]);
  const [enrollFaceId, setEnrollFaceId] = useState('');
  const [enrollNewName, setEnrollNewName] = useState('');
  const [enrollTrust, setEnrollTrust] = useState('GREEN');
  const [enrolling, setEnrolling] = useState(false);

  useEffect(() => {
    if (initialCameraId) setCameraId(initialCameraId);
  }, [initialCameraId]);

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

  const loadEvents = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.listEvents({
        cameraId: cameraId || undefined,
        alertLevel: alertLevel || undefined,
        startDate: startDate || undefined,
        endDate: endDate || undefined,
        unacknowledgedOnly: quickFilter === 'unack',
        starredOnly: quickFilter === 'starred',
        falsePositiveOnly: quickFilter === 'fp',
        fallOnly: quickFilter === 'fall',
        limit: 50,
      });
      setEvents(data.items || []);
      setTotal(data.total || 0);
      setSelectedIds([]);
    } finally {
      setLoading(false);
    }
  }, [cameraId, alertLevel, startDate, endDate, quickFilter]);

  useEffect(() => {
    loadEvents();
  }, [loadEvents, refreshToken]);

  const selectedEvent = lightboxIdx >= 0 ? events[lightboxIdx] || null : null;

  useEffect(() => {
    if (lightboxIdx < 0) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape') setLightboxIdx(-1);
      else if (e.key === 'ArrowRight' && lightboxIdx < events.length - 1) {
        setLightboxIdx((i) => i + 1);
        setBurstIdx(0);
      } else if (e.key === 'ArrowLeft' && lightboxIdx > 0) {
        setLightboxIdx((i) => i - 1);
        setBurstIdx(0);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [lightboxIdx, events.length]);

  const groupedEvents = useMemo(() => {
    const groups = [];
    let currentLabel = null;
    events.forEach((ev, idx) => {
      const lbl = getDateGroupLabel(ev.created_at);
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

  const runBulkAction = async (ids, action) => {
    try {
      await api.bulkEvents(ids, action);
      if (onToast) onToast('success', `Đã cập nhật ${ids.length} sự kiện.`);
      await loadEvents();
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  const openEnrollModal = async (ev) => {
    setEnrollEvent(ev);
    setEnrollFaceId('');
    setEnrollNewName('');
    try {
      const faces = await api.listFaces();
      setKnownFaces(faces);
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
        onToast(
          'success',
          `Đã học khuôn mặt cho "${res.name}" (Chất lượng: ${res.quality_score}/100)`
        );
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
      {/* Filter Toolbar */}
      <Card className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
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

          <div className="flex items-center gap-2">
            <a
              href={api.exportEventsCsvUrl({ cameraId, alertLevel, startDate, endDate })}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-elevated px-3 py-1.5 text-xs font-medium text-ink hover:bg-slate-800/20"
            >
              <Download className="h-3.5 w-3.5" />
              <span>Xuất CSV</span>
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
            ].map(([val, label]) => (
              <button
                key={val}
                type="button"
                onClick={() => setQuickFilter(val)}
                className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                  quickFilter === val
                    ? 'bg-indigo-600 text-white'
                    : 'border border-line bg-elevated text-muted hover:text-ink'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {selectedIds.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-muted tabular-nums">Đã chọn {selectedIds.length}:</span>
              <Button size="xs" variant="success" onClick={() => runBulkAction(selectedIds, 'ack')}>
                An toàn
              </Button>
              <Button size="xs" variant="secondary" onClick={() => runBulkAction(selectedIds, 'star')}>
                Lưu sao
              </Button>
              <Button size="xs" variant="secondary" onClick={() => runBulkAction(selectedIds, 'false_positive')}>
                Báo nhầm
              </Button>
              {isAdmin && (
                <Button size="xs" variant="danger" onClick={() => setConfirmDeleteBulk(true)}>
                  <Trash2 className="h-3 w-3" />
                  <span>Xóa</span>
                </Button>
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
          title="Chưa có sự kiện nào khớp bộ lọc"
          description="Hãy thử đổi bộ lọc ngày/camera hoặc gửi ảnh từ Webcam Simulator."
          action={
            quickFilter && (
              <Button size="sm" variant="secondary" onClick={() => setQuickFilter('')}>
                Xóa bộ lọc nhanh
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
                  const faceNames = (ev.matched_faces || [])
                    .map((f) => f.name)
                    .filter(Boolean);

                  return (
                    <Card
                      key={ev.id}
                      className="flex flex-col gap-4 p-3.5 sm:flex-row sm:items-start transition hover:border-slate-600"
                    >
                      {/* Left Image Preview */}
                      <div
                        onClick={() => {
                          setLightboxIdx(idx);
                          setBurstIdx(0);
                          setSliderPos(85);
                        }}
                        className="relative aspect-video w-full shrink-0 cursor-pointer overflow-hidden rounded-xl bg-black sm:w-64"
                      >
                        <img
                          src={ev.annotated_image_url}
                          alt={`Event ${ev.id}`}
                          className="h-full w-full object-cover"
                          loading="lazy"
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
                          className="absolute bottom-2 left-2 h-4 w-4 rounded"
                        />
                      </div>

                      {/* Right Story Content */}
                      <div className="min-w-0 flex-1 space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2 text-xs">
                            <span className="font-semibold text-ink">
                              {ev.camera_name || ev.camera_id}
                            </span>
                            <span className="text-muted tabular-nums">
                              {new Date(ev.created_at).toLocaleTimeString('vi-VN')}
                            </span>
                            {faceNames.length > 0 ? (
                              <Badge tone="green">{faceNames.join(', ')}</Badge>
                            ) : ev.person_count > 0 ? (
                              <Badge tone="red">{ev.person_count} người (Chưa rõ danh tính)</Badge>
                            ) : null}
                            {ev.plate_hint && <Badge tone="yellow">🚗 {ev.plate_hint}</Badge>}
                          </div>

                          <div className="flex items-center gap-1">
                            {ev.is_starred && <Badge tone="yellow">⭐ Đã lưu</Badge>}
                            {ev.is_false_positive && <Badge tone="neutral">Báo nhầm</Badge>}
                            {ev.acknowledged && <Badge tone="green">Đã xem</Badge>}
                          </div>
                        </div>

                        {/* Primary Vietnamese Summary */}
                        <p className="text-sm font-semibold text-ink leading-snug">
                          {ev.ai_description ||
                            (ev.person_count > 0
                              ? `Phát hiện ${ev.person_count} người trong chế độ ${ev.house_mode.toUpperCase()}.`
                              : 'Không phát hiện người trong vùng giám sát.')}
                        </p>

                        {/* Quick Story Actions */}
                        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                          <div className="flex flex-wrap gap-1.5">
                            {!ev.acknowledged && (
                              <Button
                                size="xs"
                                variant="success"
                                onClick={() => runBulkAction([ev.id], 'ack')}
                              >
                                <CheckCircle2 className="h-3.5 w-3.5" />
                                <span>An toàn</span>
                              </Button>
                            )}
                            <Button
                              size="xs"
                              variant={ev.is_starred ? 'primary' : 'secondary'}
                              onClick={() =>
                                runBulkAction([ev.id], ev.is_starred ? 'unstar' : 'star')
                              }
                            >
                              <Star className="h-3.5 w-3.5" />
                              <span>{ev.is_starred ? 'Bỏ sao' : 'Lưu sao'}</span>
                            </Button>
                            <Button
                              size="xs"
                              variant="secondary"
                              onClick={() =>
                                runBulkAction(
                                  [ev.id],
                                  ev.is_false_positive ? 'clear_fp' : 'false_positive'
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
                          </div>

                          <button
                            type="button"
                            onClick={() =>
                              setExpandedTechIds((p) => ({ ...p, [ev.id]: !p[ev.id] }))
                            }
                            className="inline-flex items-center gap-1 text-[11px] text-muted hover:text-ink"
                          >
                            <span>Xem chi tiết kỹ thuật</span>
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
        </div>
      )}

      {/* Lightbox with Interactive Before/After Comparison Slider */}
      {selectedEvent && (() => {
        const pair = getPairImages(selectedEvent);
        return (
          <div
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4 backdrop-blur-sm"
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
                    {new Date(selectedEvent.created_at).toLocaleString('vi-VN')} • Kéo thanh trượt để soi Ảnh gốc ↔ Ảnh AI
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

              {/* Interactive Before/After Image Comparison Slider */}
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
                        src={fr.annotated_image_url}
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
        open={confirmDeleteBulk}
        title="Xóa các sự kiện đã chọn?"
        message={`Xóa vĩnh viễn ${selectedIds.length} sự kiện và ảnh kèm theo? (Yêu cầu Sudo Mode)`}
        confirmLabel="Xóa vĩnh viễn"
        danger
        onConfirm={() => {
          setConfirmDeleteBulk(false);
          runBulkAction(selectedIds, 'delete');
        }}
        onCancel={() => setConfirmDeleteBulk(false)}
      />
    </section>
  );
}
