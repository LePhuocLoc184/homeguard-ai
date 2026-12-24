import React, { useState } from 'react';
import { Send, Bot, User, CheckCircle2 } from 'lucide-react';
import { api } from '../api/client';
import Card from './ui/Card';
import Button from './ui/Button';

const SAMPLE_QUESTIONS = [
  'Cổng trước có ai không?',
  'Hôm nay có chuyện gì lạ không?',
  'Có mấy cảnh báo đỏ hôm nay?',
  'Tui về nhà rồi',
];

export default function AssistantChat({ cameras, onModeConfirmed }) {
  const [question, setQuestion] = useState('');
  const [cameraId, setCameraId] = useState('');
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      text: 'Xin chào! Tôi là Quản gia AI. Bạn có thể hỏi tình hình camera hiện tại, lịch sử sự kiện hôm nay, hoặc yêu cầu đổi chế độ nhà.',
    },
  ]);
  const [loading, setLoading] = useState(false);

  const sendQuestion = async (textToSend) => {
    const q = (textToSend ?? question).trim();
    if (!q || loading) return;

    setMessages((prev) => [...prev, { role: 'user', text: q }]);
    if (!textToSend) setQuestion('');
    setLoading(true);

    try {
      const res = await api.askAssistant(q, cameraId || null);
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          text: res.answer_vi,
          intent: res.intent,
          snapshotUrls: res.snapshot_urls || [],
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

  const handleConfirmMode = async (msgIdx, targetMode) => {
    try {
      await api.setHouseMode(targetMode);
      setMessages((prev) =>
        prev.map((m, idx) =>
          idx === msgIdx
            ? {
                ...m,
                pendingAction: null,
                text: `${m.text}\n\n✅ Đã xác nhận chuyển sang chế độ ${targetMode.toUpperCase()}.`,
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

  return (
    <Card className="p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-ink">
            Quản gia AI — Hỏi đáp tiếng Việt (F20)
          </h2>
          <p className="text-xs text-muted">
            Dùng chung lõi với Telegram Bot: hỏi ảnh gần nhất, thống kê sự kiện DB, hoặc xác nhận đổi chế độ.
          </p>
        </div>

        <select
          value={cameraId}
          onChange={(e) => setCameraId(e.target.value)}
          className="min-h-[36px] rounded-[10px] border border-strong bg-surface px-3 py-1.5 text-xs text-ink"
        >
          <option value="">Tự nhận diện camera trong câu hỏi</option>
          {cameras.map((c) => (
            <option key={c.id} value={c.id}>
              Ưu tiên: {c.name}
            </option>
          ))}
        </select>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {SAMPLE_QUESTIONS.map((q) => (
          <button
            key={q}
            type="button"
            onClick={() => sendQuestion(q)}
            className="min-h-[32px] rounded-full border border-line bg-subtle px-3 py-1 text-xs font-medium text-secondary hover:border-strong hover:text-ink"
          >
            {q}
          </button>
        ))}
      </div>

      <div className="max-h-96 space-y-3 overflow-y-auto rounded-xl border border-line bg-subtle/60 p-4">
        {messages.map((m, idx) => (
          <div
            key={idx}
            className={`flex gap-2.5 ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
          >
            {m.role === 'assistant' && (
              <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-line bg-surface text-ink">
                <Bot className="h-4 w-4" />
              </div>
            )}
            <div
              className={`max-w-[82%] space-y-2 rounded-2xl px-3.5 py-2.5 text-sm whitespace-pre-line ${
                m.role === 'user'
                  ? 'bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)]'
                  : 'border border-line bg-surface text-ink'
              }`}
            >
              <div>{m.text}</div>
              {m.snapshotUrls?.length > 0 && (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {m.snapshotUrls.map((url, i) => (
                    <img
                      key={i}
                      src={url}
                      alt="Snapshot"
                      className="max-h-48 w-full rounded-lg border border-line object-cover"
                    />
                  ))}
                </div>
              )}
              {m.pendingAction?.type === 'set_mode' && (
                <Button
                  size="xs"
                  variant="success"
                  onClick={() =>
                    handleConfirmMode(idx, m.pendingAction.target_mode)
                  }
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  <span>
                    Xác nhận chuyển sang {m.pendingAction.target_mode.toUpperCase()}
                  </span>
                </Button>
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
          <div className="text-xs text-muted">Quản gia AI đang kiểm tra...</div>
        )}
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendQuestion();
        }}
        className="flex gap-2"
      >
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Nhập câu hỏi tiếng Việt (vd: Phòng khách giờ sao rồi?)..."
          className="min-h-[40px] flex-1 rounded-[10px] border border-strong bg-surface px-3.5 py-2 text-sm text-ink placeholder:text-caption focus:border-ink focus:outline-none"
        />
        <Button type="submit" disabled={loading || !question.trim()}>
          <Send className="h-4 w-4" />
          <span>Hỏi</span>
        </Button>
      </form>
    </Card>
  );
}
