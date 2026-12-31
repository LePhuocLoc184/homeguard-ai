import React, { useState, useRef, useEffect } from 'react';
import {
  Send,
  Bot,
  User,
  CheckCircle2,
  RotateCcw,
  Wrench,
  Power,
  Check,
  ExternalLink,
  VideoOff,
  Clock,
  Trash2,
} from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Button from './ui/Button';
import Badge from './ui/Badge';
import { Input, Select } from './ui/Input';
import ImageLightbox from './ui/ImageLightbox';

const QUICK_CHIPS_ADMIN = [
  { label: 'Trạng thái', cmd: '/status' },
  { label: 'Ở nhà', cmd: '/home' },
  { label: 'Vắng nhà', cmd: '/away' },
  { label: 'Ban đêm', cmd: '/night' },
  { label: 'Có khách', cmd: '/guest' },
  { label: 'Dài ngày', cmd: '/vacation' },
  { label: 'Kiểm tra cam', cmd: 'Kiểm tra các camera lúc này' },
  { label: 'Báo cáo hôm nay', cmd: '/digest' },
];

const QUICK_CHIPS_FAMILY = [
  { label: 'Nhà đang ổn không?', cmd: 'Nhà đang ổn không?' },
  { label: 'Hôm nay có gì lạ?', cmd: 'Hôm nay có gì lạ hay cảnh báo đáng chú ý không?' },
  { label: 'Ai vừa về nhà?', cmd: 'Hôm nay ai vừa về nhà?' },
  { label: 'Bật chế độ Ngủ đêm', cmd: '/night' },
];

function makeSessionId() {
  return `sess_${Math.random().toString(36).slice(2, 10)}`;
}

const INITIAL_MSG = {
  role: 'assistant',
  text: 'Xin chào! Tôi là Quản gia AI (Phase 8 Hybrid Tool-Calling). Chọn nhanh lệnh bên dưới hoặc nhập tiếng Việt để xem camera, tra cứu sự cố, bật/tắt chế độ nhà.',
};

const LEVEL_TONE = { GREEN: 'green', YELLOW: 'yellow', RED: 'red' };

export default function AssistantChat({
  cameras = [],
  telegramHidden = true,
  uiProfile = 'admin',
  onModeConfirmed,
  onNavigate,
  onToast,
}) {
  const [sessionId, setSessionId] = useState(makeSessionId);
  const [question, setQuestion] = useState('');
  const [cameraId, setCameraId] = useState('');
  const [messages, setMessages] = useState([INITIAL_MSG]);
  const [loading, setLoading] = useState(false);
  const [lightboxSlides, setLightboxSlides] = useState([]);
  const [lightboxIdx, setLightboxIdx] = useState(-1);
  const [ackedEvents, setAckedEvents] = useState({});
  const [resumedCams, setResumedCams] = useState({});
  const scrollRef = useRef(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, loading]);

  const handleResetSession = async () => {
    try {
      await api.clearAssistantHistory(sessionId);
    } catch {
      // ignore offline session cache clear failure
    }
    setSessionId(makeSessionId());
    setMessages([INITIAL_MSG]);
    if (onToast) onToast('info', 'Đã xóa cuộc trò chuyện.');
  };

  const sendQuestion = async (textToSend) => {
    const q = (textToSend ?? question).trim();
    if (!q || loading) return;

    setMessages((prev) => [...prev, { role: 'user', text: q }]);
    if (!textToSend) setQuestion('');
    setLoading(true);

    try {
      const res = await api.askAssistant(q, cameraId || null, sessionId, uiProfile);
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          text: res.answer_vi,
          intent: res.intent,
          toolsUsed: res.tools_used || [],
          snapshotUrls: res.snapshot_urls || [],
          cards: res.cards || [],
          pendingAction: res.pending_action,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', text: `Lỗi: ${err.message}` },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleConfirmMode = async (msgIdx, targetMode, delaySeconds = 0) => {
    try {
      await api.setHouseMode(targetMode, { delaySeconds });
      setMessages((prev) =>
        prev.map((m, idx) =>
          idx === msgIdx
            ? {
                ...m,
                pendingAction: null,
                text: `${m.text}\n\n${
                  delaySeconds > 0
                    ? `⏱️ Đã bắt đầu đếm ngược ${delaySeconds}s → ${targetMode.toUpperCase()}.`
                    : `✅ Đã xác nhận chuyển sang chế độ ${targetMode.toUpperCase()}.`
                }`,
              }
            : m
        )
      );
      if (onModeConfirmed) await onModeConfirmed();
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', text: `Không thể đổi chế độ: ${err.message}` },
      ]);
    }
  };

  const handleAckEventCard = async (eventId) => {
    try {
      await api.ackEvent(eventId);
      setAckedEvents((p) => ({ ...p, [eventId]: true }));
      if (onToast) onToast('success', `Đã xác nhận an toàn sự kiện #${eventId}.`);
      if (onModeConfirmed) await onModeConfirmed();
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  const handleResumeCameraCard = async (card) => {
    try {
      if (card.is_snoozed) await api.snoozeCamera(card.camera_id, 0);
      if (card.is_maintenance) await api.setCameraMaintenance(card.camera_id, 0);
      setResumedCams((p) => ({ ...p, [card.camera_id]: true }));
      if (onToast) onToast('success', `Đã bật lại cảnh báo cho ${card.name}.`);
      if (onModeConfirmed) await onModeConfirmed();
    } catch (err) {
      if (onToast) onToast('error', err.message);
    }
  };

  const openLightboxUrl = (url, caption) => {
    setLightboxSlides([{ src: url, title: caption, subtitle: 'Quản gia AI' }]);
    setLightboxIdx(0);
  };

  return (
    <Card className="flex h-[calc(100dvh-11.75rem-env(safe-area-inset-bottom)-env(safe-area-inset-top))] min-h-[300px] flex-col gap-2.5 p-3 sm:gap-3 sm:p-4 md:h-[660px] md:min-h-[520px] md:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className="min-w-0">
          <h2 className="text-sm sm:text-base font-semibold text-ink">
            Quản gia AI — Hub Điều khiển & Hỏi đáp
          </h2>
          <p className="hidden sm:block text-xs text-muted">
            {telegramHidden
              ? 'Hybrid Tool-Calling chỉ-đọc an toàn + bộ nhớ hội thoại 6 lượt, thao tác nhanh ngay trên Web & iPhone PWA.'
              : 'Hybrid Tool-Calling chỉ-đọc an toàn + bộ nhớ hội thoại ngắn hạn (6 lượt / 30 phút), dùng chung lõi với Telegram Bot.'}
          </p>
        </div>

        <div className="flex w-full sm:w-auto flex-wrap items-center gap-2">
          {uiProfile !== 'family' && (
            <Select
              value={cameraId}
              onChange={(e) => setCameraId(e.target.value)}
              className="min-w-0 flex-1 sm:w-56 sm:flex-none"
            >
              <option value="">Tự nhận diện camera trong câu hỏi</option>
              {cameras.map((c) => (
                <option key={c.id} value={c.id}>
                  Ưu tiên: {c.name}
                </option>
              ))}
            </Select>
          )}
          <Button
            type="button"
            size="sm"
            variant="secondary"
            onClick={handleResetSession}
            title="Xóa toàn bộ nội dung cuộc trò chuyện hiện tại"
          >
            <Trash2 className="h-3.5 w-3.5" />
            <span>Xóa cuộc trò chuyện</span>
          </Button>
        </div>
      </div>

      {/* Chat Messages Area */}
      <div
        ref={scrollRef}
        className="flex-1 space-y-3 overflow-y-auto overscroll-contain rounded-xl border border-line bg-subtle/60 p-3 md:p-4"
      >
        {messages.map((m, idx) => (
          <div
            key={idx}
            className={`flex gap-2.5 ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
          >
            {m.role === 'assistant' && (
              <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-accent-border bg-accent-soft text-accent-text">
                <Bot className="h-4 w-4" />
              </div>
            )}
            <div
              className={`min-w-0 max-w-[88%] sm:max-w-[80%] overflow-hidden space-y-2.5 rounded-2xl px-3.5 py-2.5 break-words whitespace-pre-line ${
                uiProfile === 'family' ? 'text-[15px] sm:text-base leading-relaxed' : 'text-sm'
              } ${
                m.role === 'user'
                  ? 'bg-accent text-accent-fg shadow-[var(--shadow-sm)]'
                  : 'border border-line bg-surface text-ink shadow-[var(--shadow-sm)]'
              }`}
            >
              {m.toolsUsed?.length > 0 && (
                <div className="flex flex-wrap items-center gap-1 pb-0.5">
                  {m.toolsUsed.map((t, ti) => (
                    <span
                      key={`${t}-${ti}`}
                      className="inline-flex items-center gap-1 rounded-md border border-line bg-subtle px-1.5 py-0.5 text-[10px] font-medium text-muted"
                    >
                      <Wrench className="h-2.5 w-2.5" />
                      <code>{t}</code>
                    </span>
                  ))}
                </div>
              )}

              <div>{m.text}</div>

              {/* Embedded Rich Cards */}
              {m.cards?.length > 0 && (
                <div className="space-y-2 pt-1">
                  {m.cards.map((card, cIdx) => {
                    if (card.type === 'digest') {
                      return (
                        <div
                          key={`digest-${cIdx}`}
                          className="rounded-xl border border-line bg-subtle p-3 text-xs space-y-2"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-ink">{card.title}</span>
                            {onNavigate && (
                              <button
                                type="button"
                                onClick={() => onNavigate('analytics')}
                                className="inline-flex items-center gap-1 text-[11px] font-medium text-ink hover:underline"
                              >
                                <span>Xem Phân tích</span>
                                <ExternalLink className="h-3 w-3" />
                              </button>
                            )}
                          </div>
                          <div className="grid grid-cols-4 gap-2 text-center tabular-nums">
                            <div className="rounded-lg border border-line bg-surface py-1.5">
                              <div className="text-[10px] text-muted">Tổng</div>
                              <div className="font-semibold text-ink">{card.total ?? 0}</div>
                            </div>
                            <div className="rounded-lg border border-line bg-surface py-1.5">
                              <div className="text-[10px] text-[#E95D3A]">RED</div>
                              <div className="font-semibold text-ink">{card.red ?? 0}</div>
                            </div>
                            <div className="rounded-lg border border-line bg-surface py-1.5">
                              <div className="text-[10px] text-[#B45309] dark:text-[#FACC15]">YELLOW</div>
                              <div className="font-semibold text-ink">{card.yellow ?? 0}</div>
                            </div>
                            <div className="rounded-lg border border-line bg-surface py-1.5">
                              <div className="text-[10px] text-[#D94E2D]">Té ngã</div>
                              <div className="font-semibold text-ink">{card.fall ?? 0}</div>
                            </div>
                          </div>
                        </div>
                      );
                    }

                    if (card.type === 'camera') {
                      const wasResumed = resumedCams[card.camera_id];
                      const paused = !wasResumed && (card.is_snoozed || card.is_maintenance);
                      return (
                        <div
                          key={`cam-${card.camera_id}-${cIdx}`}
                          className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-line bg-subtle p-2.5 text-xs"
                        >
                          <div className="flex min-w-0 items-center gap-2.5">
                            {card.thumbnail_url ? (
                              <button
                                type="button"
                                onClick={() => openLightboxUrl(card.thumbnail_url, card.name)}
                                className="h-10 w-14 shrink-0 overflow-hidden rounded-lg border border-line bg-surface"
                              >
                                <img
                                  src={card.thumbnail_url}
                                  alt={card.name}
                                  className="h-full w-full object-cover"
                                />
                              </button>
                            ) : (
                              <div className="flex h-10 w-14 shrink-0 items-center justify-center rounded-lg border border-line bg-surface text-muted">
                                <VideoOff className="h-4 w-4" />
                              </div>
                            )}
                            <div className="min-w-0">
                              <div className="truncate font-semibold text-ink">{card.name}</div>
                              <div className="text-[11px] text-muted tabular-nums">
                                {card.last_seen_vn}
                              </div>
                            </div>
                          </div>
                          <div className="flex shrink-0 items-center gap-1.5">
                            <Badge
                              tone={
                                card.is_offline
                                  ? 'red'
                                  : paused
                                    ? 'yellow'
                                    : card.is_active
                                      ? 'green'
                                      : 'neutral'
                              }
                            >
                              {card.is_offline
                                ? 'OFFLINE'
                                : paused
                                  ? card.is_snoozed
                                    ? 'Tạm tắt'
                                    : 'Bảo trì'
                                  : card.is_active
                                    ? 'Online'
                                    : 'Tắt'}
                            </Badge>
                            {paused && (
                              <Button
                                size="xs"
                                variant="secondary"
                                onClick={() => handleResumeCameraCard(card)}
                              >
                                <Power className="h-3 w-3" />
                                <span>Bật lại cam</span>
                              </Button>
                            )}
                          </div>
                        </div>
                      );
                    }

                    if (card.type === 'event') {
                      const isAcked = Boolean(card.acknowledged || ackedEvents[card.event_id]);
                      return (
                        <div
                          key={`ev-${card.event_id}-${cIdx}`}
                          className="flex flex-col sm:flex-row sm:items-start justify-between gap-2.5 rounded-xl border border-line bg-subtle p-2.5 text-xs"
                        >
                          <div className="flex min-w-0 items-start gap-2.5">
                            {card.thumbnail_url && (
                              <button
                                type="button"
                                onClick={() =>
                                  openLightboxUrl(
                                    card.thumbnail_url,
                                    `${card.camera_name} (${card.time_vn})`
                                  )
                                }
                                className="h-12 w-16 shrink-0 overflow-hidden rounded-lg border border-line bg-surface"
                              >
                                <img
                                  src={card.thumbnail_url}
                                  alt={card.camera_name}
                                  className="h-full w-full object-cover"
                                />
                              </button>
                            )}
                            <div className="min-w-0 space-y-0.5">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <Badge tone={LEVEL_TONE[card.alert_level] || 'neutral'}>
                                  {card.fall_detected ? 'TÉ NGÃ' : card.alert_level}
                                </Badge>
                                <span className="font-semibold text-ink">
                                  {card.camera_name}
                                </span>
                                <span className="text-[11px] text-muted tabular-nums">
                                  {card.time_vn}
                                </span>
                              </div>
                              <div className="line-clamp-2 text-[11px] text-muted">
                                {card.summary}
                              </div>
                            </div>
                          </div>

                          <div className="flex shrink-0 flex-col items-end gap-1">
                            {!isAcked ? (
                              <Button
                                size="xs"
                                variant="secondary"
                                onClick={() => handleAckEventCard(card.event_id)}
                              >
                                <Check className="h-3 w-3" />
                                <span>Đã xem</span>
                              </Button>
                            ) : (
                              <span className="text-[10px] font-semibold text-[#065F46] dark:text-[#6EE7B7]">
                                ✓ Đã xem
                              </span>
                            )}
                            {onNavigate && (
                              <button
                                type="button"
                                onClick={() =>
                                  onNavigate('timeline', { cameraId: card.camera_id })
                                }
                                className="text-[10px] text-muted hover:text-ink"
                              >
                                Mở Timeline
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    }

                    return null;
                  })}
                </div>
              )}

              {m.snapshotUrls?.length > 0 && !(m.cards?.some((c) => c.thumbnail_url)) && (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {m.snapshotUrls.map((url, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => openLightboxUrl(url, 'Ảnh camera gần nhất')}
                      className="overflow-hidden rounded-lg border border-line bg-subtle"
                    >
                      <img
                        src={url}
                        alt="Snapshot"
                        className="max-h-48 w-full object-cover"
                      />
                    </button>
                  ))}
                </div>
              )}

              {m.pendingAction?.type === 'set_mode' && (
                <div className="flex flex-wrap items-center gap-1.5 pt-1">
                  <Button
                    size="xs"
                    variant="success"
                    onClick={() =>
                      handleConfirmMode(idx, m.pendingAction.target_mode, 0)
                    }
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    <span>
                      Xác nhận chuyển {m.pendingAction.target_mode.toUpperCase()}
                    </span>
                  </Button>
                  {['away', 'night', 'vacation'].includes(m.pendingAction.target_mode) && (
                    <Button
                      size="xs"
                      variant="secondary"
                      onClick={() =>
                        handleConfirmMode(idx, m.pendingAction.target_mode, 30)
                      }
                    >
                      <Clock className="h-3.5 w-3.5" />
                      <span>Trễ rời nhà 30s</span>
                    </Button>
                  )}
                </div>
              )}
            </div>
            {m.role === 'user' && (
              <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-elevated text-ink">
                <User className="h-4 w-4" />
              </div>
            )}
          </div>
        ))}
        {loading && (
          <div className="text-xs text-muted">Quản gia AI đang tra cứu dữ liệu...</div>
        )}
      </div>

      {/* Horizontal Quick Command Chips */}
      <div className="touch-scroll-x flex shrink-0 items-center gap-1.5 overflow-x-auto pb-0.5 no-scrollbar">
        {(uiProfile === 'family' ? QUICK_CHIPS_FAMILY : QUICK_CHIPS_ADMIN).map((chip) => (
          <button
            key={chip.label}
            type="button"
            disabled={loading}
            onClick={() => sendQuestion(chip.cmd)}
            className={`pressable shrink-0 whitespace-nowrap rounded-full border border-line bg-subtle font-medium text-ink transition-colors hover:border-accent-border hover:bg-accent-soft hover:text-accent-text disabled:opacity-50 ${
              uiProfile === 'family'
                ? 'min-h-[46px] px-4 py-2 text-sm'
                : 'min-h-[40px] sm:min-h-[34px] px-3 py-1 text-xs'
            }`}
          >
            {chip.label}
          </button>
        ))}
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendQuestion();
        }}
        className="flex shrink-0 gap-2 pb-safe sm:pb-0"
      >
        <Input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onFocus={() => {
            setTimeout(() => {
              if (scrollRef.current) {
                scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
              }
            }, 250);
          }}
          placeholder="Hỏi tình trạng nhà, kiểm tra cam hoặc đổi chế độ..."
          className="min-w-0 flex-1"
        />
        <Button
          type="submit"
          size={uiProfile === 'family' ? 'lg' : 'icon'}
          className={uiProfile === 'family' ? 'min-h-[48px] px-4 shrink-0' : 'sm:w-auto sm:px-4 shrink-0'}
          disabled={loading || !question.trim()}
        >
          <Send className="h-4 w-4" />
          <span className={uiProfile === 'family' ? 'inline' : 'hidden sm:inline'}>Gửi</span>
        </Button>
      </form>

      <ImageLightbox
        uiProfile={uiProfile}
        open={lightboxIdx >= 0}
        slides={lightboxSlides}
        index={Math.max(0, lightboxIdx)}
        onIndexChange={setLightboxIdx}
        onClose={() => setLightboxIdx(-1)}
      />
    </Card>
  );
}
