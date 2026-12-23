import React, { useState, useEffect, useCallback } from 'react';
import {
  RefreshCw,
  X,
  CheckCircle2,
  Star,
  AlertOctagon,
  Download,
  LayoutGrid,
  List,
  ChevronLeft,
  ChevronRight,
  Trash2,
} from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Badge from './ui/Badge';
import Button from './ui/Button';
import ConfirmDialog from './ui/ConfirmDialog';

const LEVEL_TONE = { GREEN: 'green', YELLOW: 'yellow', RED: 'red' };

export default function EventTimeline({
  cameras,
  refreshToken,
  initialCameraId = '',
  isAdmin = true,
  onToast,
}) {
  const [events, setEvents] = useState([]);
  const [total, setTotal] = useState(0);
  const [cameraId, setCameraId] = useState(initialCameraId);
  const [alertLevel, setAlertLevel] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [quickFilter, setQuickFilter] = useState(''); // '' | 'unack' | 'starred' | 'fp' | 'fall'
  const [viewMode, setViewMode] = useState('grid'); // 'grid' | 'compact'
  const [selectedIds, setSelectedIds] = useState([]);
  const [loading, setLoading] = useState(false);

  // Lightbox state
  const [lightboxIdx, setLightboxIdx] = useState(-1);
  const [showRaw, setShowRaw] = useState(false);
  const [burstIdx, setBurstIdx] = useState(0);
  const [confirmDeleteBulk, setConfirmDeleteBulk] = useState(false);

  useEffect(() => {
    if (initialCameraId) setCameraId(initialCameraId);
  }, [initialCameraId]);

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
        limit: 48,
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

  // Lightbox keyboard navigation
  useEffect(() => {
    if (lightboxIdx < 0) return;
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

  const toggleSelect = (id) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const runBulkAction = async (ids, action) => {
    try {
      await api.bulkEvents(ids, action);
      if (onToast) onToast('success', `Đã áp dụng thao tác "${action}" cho ${ids.length} sự kiện.`);
      await loadEvents();
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  const getLightboxImage = (ev) => {
    if (!ev) return '';
    if (ev.burst_frames?.length > 0 && ev.burst_frames[burstIdx]) {
      const f = ev.burst_frames[burstIdx];
      return showRaw ? f.raw_image_url : f.annotated_image_url;
    }
    return showRaw ? ev.raw_image_url : ev.annotated_image_url;
  };

  return (
    <section className="space-y-4">
      <Card className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <div>
              <label className="mb-1 block text-[11px] text-muted">Camera</label>
              <select
                value={cameraId}
                onChange={(e) => setCameraId(e.target.value)}
                className="rounded-xl border border-line bg-elevated px-3 py-1.5 text-xs text-ink"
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
                className="rounded-xl border border-line bg-elevated px-3 py-1.5 text-xs text-ink"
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
                className="rounded-xl border border-line bg-elevated px-2.5 py-1.5 text-xs text-ink"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-muted">Đến ngày</label>
              <input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="rounded-xl border border-line bg-elevated px-2.5 py-1.5 text-xs text-ink"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <a
              href={api.exportEventsCsvUrl({ cameraId, alertLevel, startDate, endDate })}
              className="inline-flex items-center gap-1.5 rounded-xl border border-line bg-elevated px-3 py-1.5 text-xs font-medium text-ink hover:bg-slate-800/20"
            >
              <Download className="h-3.5 w-3.5" />
              <span>Xuất CSV</span>
            </a>

            <div className="flex rounded-xl border border-line bg-elevated p-0.5">
              <button
                type="button"
                onClick={() => setViewMode('grid')}
                className={`rounded-lg p-1.5 ${viewMode === 'grid' ? 'bg-indigo-600 text-white' : 'text-muted'}`}
                title="Xem dạng lưới"
              >
                <LayoutGrid className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setViewMode('compact')}
                className={`rounded-lg p-1.5 ${viewMode === 'compact' ? 'bg-indigo-600 text-white' : 'text-muted'}`}
                title="Xem danh sách gọn"
              >
                <List className="h-3.5 w-3.5" />
              </button>
            </div>

            <Button variant="secondary" size="sm" onClick={loadEvents} disabled={loading}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              <span>({total})</span>
            </Button>
          </div>
        </div>

        {/* Quick filter chips */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <div className="flex flex-wrap gap-1.5">
            {[
              ['', 'Tất cả'],
              ['unack', 'Chưa xem'],
              ['starred', '⭐ Quan trọng'],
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
              <span className="text-xs text-muted">Đã chọn {selectedIds.length}:</span>
              <Button size="xs" variant="success" onClick={() => runBulkAction(selectedIds, 'ack')}>
                Đã xem
              </Button>
              <Button size="xs" variant="secondary" onClick={() => runBulkAction(selectedIds, 'star')}>
                Gắn sao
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

      {events.length === 0 ? (
        <Card className="py-10 text-center text-sm text-muted">
          Chưa có sự kiện nào khớp bộ lọc.
        </Card>
      ) : viewMode === 'grid' ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {events.map((ev, idx) => (
            <article
              key={ev.id}
              className="glass-panel overflow-hidden rounded-2xl transition hover:border-indigo-500/40"
            >
              <div
                className="relative aspect-video cursor-pointer bg-slate-950"
                onClick={() => {
                  setLightboxIdx(idx);
                  setShowRaw(false);
                  setBurstIdx(0);
                }}
              >
                <img
                  src={ev.annotated_image_url}
                  alt={`Event ${ev.id}`}
                  className="h-full w-full object-cover"
                  loading="lazy"
                />
                <div className="absolute left-2 top-2 flex gap-1">
                  <Badge tone={LEVEL_TONE[ev.alert_level] || 'green'}>
                    {ev.fall_detected ? 'TÉ NGÃ' : ev.alert_level}
                  </Badge>
                  {ev.is_starred && <Badge tone="yellow">⭐</Badge>}
                  {ev.is_false_positive && <Badge tone="neutral">Báo nhầm</Badge>}
                </div>
                <span className="absolute right-2 top-2 rounded-full bg-slate-950/80 px-2 py-0.5 text-[11px] text-slate-200">
                  {ev.person_count} người
                  {ev.burst_frames?.length > 1 ? ` • ${ev.burst_frames.length}f` : ''}
                </span>
                <input
                  type="checkbox"
                  checked={selectedIds.includes(ev.id)}
                  onClick={(e) => e.stopPropagation()}
                  onChange={() => toggleSelect(ev.id)}
                  className="absolute bottom-2 left-2 h-4 w-4 rounded"
                />
                {ev.acknowledged && (
                  <span className="absolute bottom-2 right-2 inline-flex items-center gap-1 rounded-full bg-emerald-600/90 px-2 py-0.5 text-[10px] font-semibold text-white">
                    <CheckCircle2 className="h-3 w-3" />
                    Đã xem
                  </span>
                )}
              </div>
              <div className="p-3 space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-ink">{ev.camera_name || ev.camera_id}</span>
                  <span className="uppercase text-muted">{ev.source}</span>
                </div>
                <p className="text-[11px] text-muted">
                  {new Date(ev.created_at).toLocaleString('vi-VN')}
                </p>
                <p className="line-clamp-2 text-xs text-ink/90" title={ev.ai_description || ev.notes}>
                  {ev.ai_description || ev.notes}
                </p>
              </div>
            </article>
          ))}
        </div>
      ) : (
        <Card className="divide-y divide-line p-0 overflow-hidden">
          {events.map((ev, idx) => (
            <div
              key={ev.id}
              onClick={() => {
                setLightboxIdx(idx);
                setShowRaw(false);
                setBurstIdx(0);
              }}
              className="flex cursor-pointer items-center gap-3 px-4 py-2.5 hover:bg-indigo-500/5"
            >
              <input
                type="checkbox"
                checked={selectedIds.includes(ev.id)}
                onClick={(e) => e.stopPropagation()}
                onChange={() => toggleSelect(ev.id)}
              />
              <img
                src={ev.annotated_image_url}
                alt=""
                className="h-11 w-16 shrink-0 rounded-lg object-cover bg-slate-950"
              />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-xs font-semibold text-ink">{ev.camera_name}</span>
                  <Badge tone={LEVEL_TONE[ev.alert_level] || 'green'}>
                    {ev.fall_detected ? 'TÉ NGÃ' : ev.alert_level}
                  </Badge>
                  {ev.is_starred && <Badge tone="yellow">⭐</Badge>}
                  {ev.is_false_positive && <Badge tone="neutral">Báo nhầm</Badge>}
                </div>
                <p className="truncate text-xs text-muted">{ev.ai_description || ev.notes}</p>
              </div>
              <div className="text-right text-[11px] text-muted whitespace-nowrap">
                {new Date(ev.created_at).toLocaleString('vi-VN')}
              </div>
            </div>
          ))}
        </Card>
      )}

      {/* Lightbox Detail Modal */}
      {selectedEvent && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4 backdrop-blur-sm"
          onClick={() => setLightboxIdx(-1)}
        >
          <div
            className="max-h-[94vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-line bg-elevated p-4 space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="flex items-center gap-2">
                  <h3 className="text-base font-semibold text-ink">
                    {selectedEvent.camera_name} (#{selectedEvent.id})
                  </h3>
                  <Badge tone={LEVEL_TONE[selectedEvent.alert_level] || 'green'}>
                    {selectedEvent.fall_detected ? '⚠️ NGHI VẤN TÉ NGÃ' : selectedEvent.alert_level}
                  </Badge>
                  {selectedEvent.suspicious_flags?.map((f) => (
                    <Badge key={f} tone="red">{f}</Badge>
                  ))}
                </div>
                <p className="text-xs text-muted">
                  {new Date(selectedEvent.created_at).toLocaleString('vi-VN')} • Mode:{' '}
                  {selectedEvent.house_mode} • Nguồn: {selectedEvent.source}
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

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex gap-1.5">
                <Button
                  size="xs"
                  variant={!showRaw ? 'primary' : 'secondary'}
                  onClick={() => setShowRaw(false)}
                >
                  Ảnh vẽ ROI / Box
                </Button>
                <Button
                  size="xs"
                  variant={showRaw ? 'primary' : 'secondary'}
                  onClick={() => setShowRaw(true)}
                >
                  Ảnh gốc (Raw)
                </Button>
              </div>
              <a
                href={api.eventEvidenceZipUrl(selectedEvent.id)}
                className="inline-flex items-center gap-1 rounded-lg border border-line bg-elevated px-2.5 py-1 text-xs font-medium text-ink hover:bg-slate-800/20"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Tải gói bằng chứng (.zip)</span>
              </a>
            </div>

            <img
              src={getLightboxImage(selectedEvent)}
              alt="Event detail"
              className="max-h-[55vh] w-full rounded-xl border border-line bg-slate-950 object-contain"
            />

            {selectedEvent.burst_frames?.length > 1 && (
              <div className="flex gap-2 overflow-x-auto pb-1">
                {selectedEvent.burst_frames.map((fr, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => setBurstIdx(i)}
                    className={`shrink-0 overflow-hidden rounded-lg border-2 ${
                      burstIdx === i ? 'border-indigo-500' : 'border-transparent opacity-70'
                    }`}
                  >
                    <img
                      src={fr.annotated_image_url}
                      alt={`Burst ${i + 1}`}
                      className="h-14 w-20 object-cover"
                    />
                  </button>
                ))}
              </div>
            )}

            {selectedEvent.ai_description && (
              <div className="rounded-xl border border-purple-500/30 bg-purple-500/10 px-3 py-2 text-xs text-purple-100">
                <strong>Mô tả AI ({selectedEvent.vision_provider}):</strong>{' '}
                {selectedEvent.ai_description}
                {selectedEvent.fall_reason_vi ? ` • Té ngã: ${selectedEvent.fall_reason_vi}` : ''}
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
              <span>{selectedEvent.notes}</span>
              <div className="flex flex-wrap gap-1.5">
                <Button
                  size="xs"
                  variant={selectedEvent.is_starred ? 'primary' : 'secondary'}
                  onClick={() =>
                    runBulkAction([selectedEvent.id], selectedEvent.is_starred ? 'unstar' : 'star')
                  }
                >
                  <Star className="h-3.5 w-3.5" />
                  <span>{selectedEvent.is_starred ? 'Bỏ sao' : 'Quan trọng'}</span>
                </Button>
                <Button
                  size="xs"
                  variant={selectedEvent.is_false_positive ? 'danger' : 'secondary'}
                  onClick={() =>
                    runBulkAction(
                      [selectedEvent.id],
                      selectedEvent.is_false_positive ? 'clear_fp' : 'false_positive'
                    )
                  }
                >
                  <AlertOctagon className="h-3.5 w-3.5" />
                  <span>{selectedEvent.is_false_positive ? 'Hủy báo nhầm' : 'Báo nhầm'}</span>
                </Button>
                {!selectedEvent.acknowledged && (
                  <Button
                    size="xs"
                    variant="success"
                    onClick={() => runBulkAction([selectedEvent.id], 'ack')}
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    <span>Đã xem</span>
                  </Button>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={confirmDeleteBulk}
        title="Xóa các sự kiện đã chọn?"
        message={`Bạn chắc chắn muốn xóa vĩnh viễn ${selectedIds.length} sự kiện và file ảnh kèm theo?`}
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
