import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowDown,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  HelpCircle,
  Layers,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Wrench,
  X,
} from 'lucide-react';
import Modal from './ui/Modal';
import Badge from './ui/Badge';
import Button from './ui/Button';
import SegmentedControl from './ui/SegmentedControl';
import { CAMERA_BRANDS } from '../data/cameraBrands';
import {
  COMMON_SETUP_STEPS,
  CONNECTION_GLOSSARY,
  CONNECTION_METHODS_DOCS,
  METHOD_DECISION_GUIDE,
  TROUBLESHOOT_ROWS,
} from '../data/cameraConnectionDocs';

const GUIDE_TABS = [
  { id: 'methods', label: '4 cách kết nối', icon: Layers },
  { id: 'compare', label: 'So sánh & Chọn nhanh', icon: Sparkles },
  { id: 'brands', label: '10 hãng camera', icon: BookOpen },
  { id: 'glossary', label: 'Thuật ngữ', icon: HelpCircle },
  { id: 'security', label: 'Bảo mật & Lỗi', icon: ShieldAlert },
];

const METHOD_LIST = Object.values(CONNECTION_METHODS_DOCS);

export default function CameraBrandsGuideModal({
  open,
  onClose,
  initialTab = 'methods',
  onSelectMode,
}) {
  const [activeTab, setActiveTab] = useState(initialTab || 'methods');
  const [brandQuery, setBrandQuery] = useState('');
  const [glossaryQuery, setGlossaryQuery] = useState('');
  const [pickedGuideId, setPickedGuideId] = useState('');

  useEffect(() => {
    if (open && initialTab) {
      setActiveTab(initialTab);
    }
  }, [open, initialTab]);

  const filteredBrands = useMemo(() => {
    const q = brandQuery.trim().toLowerCase();
    if (!q) return CAMERA_BRANDS;
    return CAMERA_BRANDS.filter(
      (b) =>
        b.name.toLowerCase().includes(q) ||
        b.subtitle.toLowerCase().includes(q) ||
        b.summary.toLowerCase().includes(q) ||
        b.recommendedBadge.toLowerCase().includes(q)
    );
  }, [brandQuery]);

  const filteredGlossary = useMemo(() => {
    const q = glossaryQuery.trim().toLowerCase();
    if (!q) return CONNECTION_GLOSSARY;
    return CONNECTION_GLOSSARY.filter(
      (g) =>
        g.term.toLowerCase().includes(q) ||
        g.shortTag.toLowerCase().includes(q) ||
        g.plainMeaning.toLowerCase().includes(q) ||
        g.whyItMatters.toLowerCase().includes(q)
    );
  }, [glossaryQuery]);

  if (!open) return null;

  const pickedDecision = METHOD_DECISION_GUIDE.find((d) => d.id === pickedGuideId) || null;
  const pickedDoc = pickedDecision
    ? CONNECTION_METHODS_DOCS[pickedDecision.recommendedKey]
    : null;

  return (
    <Modal
      title="Tài liệu & Sổ tay kết nối Camera"
      subtitle="Hiểu rõ 4 kiểu kết nối, tra cứu 10 hãng phổ biến, thuật ngữ đời thường & xử lý lỗi tiếng Việt"
      onClose={onClose}
      maxWidth="max-w-4xl"
    >
      <div className="space-y-4 text-xs">
        <SegmentedControl
          options={GUIDE_TABS}
          value={activeTab}
          onChange={setActiveTab}
          scrollable
          accent
          className="w-full"
        />

        {/* TAB 1: 4 Methods Detail */}
        {activeTab === 'methods' && (
          <div className="anim-fade-in space-y-3.5">
            {METHOD_LIST.map((m) => (
              <div
                key={m.id}
                className="rounded-2xl border border-line bg-subtle/60 p-3.5 sm:p-4 space-y-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <h4 className="text-sm font-semibold text-ink">{m.title}</h4>
                      <Badge tone={m.modeId === 'ftp' ? 'safe' : m.modeId === 'http' ? 'brand' : 'neutral'}>
                        {m.shortTag}
                      </Badge>
                    </div>
                    <p className="text-xs text-muted leading-relaxed">{m.oneLiner}</p>
                  </div>
                  {onSelectMode && (
                    <Button
                      type="button"
                      size="xs"
                      variant="secondary"
                      onClick={() => {
                        onSelectMode(m.modeId);
                        onClose();
                      }}
                    >
                      <span>Dùng cách này</span>
                      <ArrowRight className="h-3 w-3" />
                    </Button>
                  )}
                </div>

                {/* Flow Diagram */}
                <div className="flex flex-col sm:flex-row sm:items-stretch gap-1.5">
                  {m.dataFlowSteps.map((st, idx) => (
                    <React.Fragment key={st.label}>
                      <div className="flex-1 rounded-xl border border-line bg-surface px-2.5 py-2">
                        <div className="text-[10px] font-bold text-accent-text tabular-nums">
                          {idx + 1}. {st.label}
                        </div>
                        <div className="mt-0.5 text-[11px] text-muted leading-snug">
                          {st.detail}
                        </div>
                      </div>
                      {idx < m.dataFlowSteps.length - 1 && (
                        <div className="flex items-center justify-center text-muted py-0.5 sm:py-0">
                          <ArrowDown className="h-3.5 w-3.5 sm:hidden" />
                          <ArrowRight className="hidden sm:block h-3.5 w-3.5 shrink-0" />
                        </div>
                      )}
                    </React.Fragment>
                  ))}
                </div>

                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  <div className="rounded-xl border border-line bg-surface p-3 space-y-1.5">
                    <div className="font-semibold text-[var(--status-safe)]">
                      Ưu điểm & Phù hợp nhất
                    </div>
                    <p className="text-[11px] text-ink">
                      <strong>Dùng cho:</strong> {m.bestFor}
                    </p>
                    <ul className="space-y-1 text-[11px] text-muted">
                      {m.pros.map((p, i) => (
                        <li key={i} className="flex items-start gap-1.5">
                          <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--status-safe)]" />
                          <span>{p}</span>
                        </li>
                      ))}
                    </ul>
                  </div>

                  <div className="rounded-xl border border-line bg-surface p-3 space-y-1.5">
                    <div className="font-semibold text-[var(--status-warn)]">
                      Yêu cầu & Lỗi hay gặp
                    </div>
                    <ul className="space-y-1 text-[11px] text-muted">
                      {m.requirements.map((r, i) => (
                        <li key={`req-${i}`} className="flex items-start gap-1.5">
                          <Wrench className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted" />
                          <span>{r}</span>
                        </li>
                      ))}
                      {m.commonMistakes.map((err, i) => (
                        <li key={`err-${i}`} className="flex items-start gap-1.5 text-ink">
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--status-warn)]" />
                          <span>{err}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>

                <div className="rounded-xl border border-line bg-surface px-3 py-2 text-[11px] text-muted">
                  <strong className="text-ink">Lưu ý bảo mật:</strong> {m.securityNote}
                </div>
              </div>
            ))}
          </div>
        )}

        {/* TAB 2: Comparison & Decision Picker */}
        {activeTab === 'compare' && (
          <div className="anim-fade-in space-y-4">
            <div className="rounded-2xl border border-line bg-subtle p-3.5 space-y-2.5">
              <div className="font-semibold text-ink">
                Tôi nên chọn cách nào? (Chạm vào tình huống của bạn)
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {METHOD_DECISION_GUIDE.map((q) => {
                  const active = pickedGuideId === q.id;
                  return (
                    <button
                      key={q.id}
                      type="button"
                      onClick={() => setPickedGuideId(q.id)}
                      className={`pressable min-h-[54px] rounded-xl border p-3 text-left transition-colors ${
                        active
                          ? 'border-accent bg-accent-soft text-accent-text'
                          : 'border-line bg-surface text-ink hover:border-strong'
                      }`}
                    >
                      <div className="font-semibold leading-snug">{q.question}</div>
                      <div className="mt-1 text-[11px] text-muted">{q.yesHint}</div>
                    </button>
                  );
                })}
              </div>

              {pickedDecision && pickedDoc && (
                <div className="anim-fade-in flex flex-wrap items-center justify-between gap-3 rounded-xl border border-accent-border bg-surface p-3">
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[11px] text-muted">Gợi ý phù hợp nhất:</span>
                      <span className="font-semibold text-accent-text">{pickedDoc.title}</span>
                    </div>
                    <p className="text-[11px] text-muted">{pickedDecision.reason}</p>
                  </div>
                  {onSelectMode && (
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => {
                        onSelectMode(pickedDecision.recommendedMode);
                        onClose();
                      }}
                    >
                      <span>Chọn kiểu này</span>
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Button>
                  )}
                </div>
              )}
            </div>

            <div className="space-y-2">
              <div className="font-semibold text-ink">Bảng so sánh nhanh 4 cách kết nối</div>
              <div className="overflow-x-auto rounded-xl border border-line">
                <table className="w-full min-w-[640px] text-left text-[11px]">
                  <thead className="border-b border-line bg-subtle font-semibold text-ink">
                    <tr>
                      <th className="py-2.5 px-3">Phương thức</th>
                      <th className="py-2.5 px-3">Độ khó</th>
                      <th className="py-2.5 px-3">Tải CPU/RAM</th>
                      <th className="py-2.5 px-3">Máy trung gian</th>
                      <th className="py-2.5 px-3">Hỗ trợ thiết bị</th>
                      <th className="py-2.5 px-3">Bảo mật</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {METHOD_LIST.map((m) => (
                      <tr key={m.id} className="bg-surface align-top">
                        <td className="py-2.5 px-3 font-semibold text-ink whitespace-nowrap">
                          {m.title.split(' (')[0]}
                          <div className="mt-0.5 text-[10px] font-normal text-accent-text">
                            {m.shortTag}
                          </div>
                        </td>
                        <td className="py-2.5 px-3 text-muted">{m.comparison.difficulty}</td>
                        <td className="py-2.5 px-3 text-ink">{m.comparison.cpuCost}</td>
                        <td className="py-2.5 px-3 text-muted">{m.comparison.extraDevice}</td>
                        <td className="py-2.5 px-3 text-muted">{m.comparison.cameraSupport}</td>
                        <td className="py-2.5 px-3 text-ink">{m.comparison.securityLevel}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {/* TAB 3: 10 Camera Brands */}
        {activeTab === 'brands' && (
          <div className="anim-fade-in space-y-4">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
              <input
                type="text"
                value={brandQuery}
                onChange={(e) => setBrandQuery(e.target.value)}
                placeholder="Tìm hãng camera (VD: Ezviz, Tapo, Hikvision, ESP32...)"
                className="min-h-[44px] w-full rounded-xl border border-line bg-elevated pl-9 pr-9 text-base sm:text-xs text-ink"
              />
              {brandQuery && (
                <button
                  type="button"
                  onClick={() => setBrandQuery('')}
                  aria-label="Xóa tìm kiếm"
                  className="absolute right-2 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center text-muted hover:text-ink"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            <div className="rounded-xl border border-line bg-subtle p-3.5 space-y-2">
              <h4 className="font-semibold text-ink">Quy trình 5 bước chuẩn cho mọi camera</h4>
              <ol className="list-decimal space-y-1 pl-4 text-muted leading-relaxed">
                {COMMON_SETUP_STEPS.map((st, idx) => (
                  <li key={idx}>{st}</li>
                ))}
              </ol>
            </div>

            <div className="space-y-2">
              <h4 className="font-semibold text-ink">
                Danh mục {filteredBrands.length} hãng / nguồn hỗ trợ
              </h4>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {filteredBrands.map((b) => (
                  <div key={b.id} className="rounded-xl border border-line bg-surface p-3 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <div>
                        <span className="text-sm font-semibold text-ink">{b.name}</span>
                        <span className="ml-1.5 text-[11px] text-muted">{b.subtitle}</span>
                      </div>
                      <Badge
                        tone={
                          b.recommendedMode === 'ftp'
                            ? 'safe'
                            : b.recommendedMode === 'http'
                              ? 'brand'
                              : 'neutral'
                        }
                      >
                        {b.recommendedBadge}
                      </Badge>
                    </div>
                    <p className="text-[11px] text-muted">{b.summary}</p>
                    {b.mainPath && (
                      <div className="rounded-lg border border-line bg-subtle px-2.5 py-1.5 text-[11px] space-y-0.5 tabular-nums">
                        <div>
                          <span className="text-muted">Main: </span>
                          <code className="break-all text-ink">{b.mainPath(1)}</code>
                        </div>
                        <div>
                          <span className="text-muted">Sub: </span>
                          <code className="break-all text-ink">{b.subPath(1)}</code>
                        </div>
                      </div>
                    )}
                    {b.ftpSteps && (
                      <p className="text-[11px] text-secondary">
                        <strong>FTP:</strong> {b.ftpSteps}
                      </p>
                    )}
                    <p className="text-[11px] text-[var(--status-warn)]">{b.passwordWarning}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* TAB 4: Plain-Vietnamese Glossary */}
        {activeTab === 'glossary' && (
          <div className="anim-fade-in space-y-3.5">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
              <input
                type="text"
                value={glossaryQuery}
                onChange={(e) => setGlossaryQuery(e.target.value)}
                placeholder="Tìm thuật ngữ (VD: RTSP, Passive, SFTP, Sub-stream, Tailscale...)"
                className="min-h-[44px] w-full rounded-xl border border-line bg-elevated pl-9 pr-9 text-base sm:text-xs text-ink"
              />
              {glossaryQuery && (
                <button
                  type="button"
                  onClick={() => setGlossaryQuery('')}
                  aria-label="Xóa từ khóa thuật ngữ"
                  className="absolute right-2 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center text-muted hover:text-ink"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {filteredGlossary.map((g) => (
                <div key={g.id} className="rounded-xl border border-line bg-surface p-3 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="text-xs font-semibold text-ink">{g.term}</span>
                    <Badge tone="brand">{g.shortTag}</Badge>
                  </div>
                  <p className="text-[11px] text-ink leading-relaxed">{g.plainMeaning}</p>
                  <p className="text-[11px] text-muted leading-relaxed">
                    <strong className="text-secondary">Vì sao cần biết:</strong> {g.whyItMatters}
                  </p>
                  <div className="rounded-lg border border-line bg-subtle px-2.5 py-1.5 text-[11px]">
                    <span className="text-muted">Ví dụ: </span>
                    <code className="break-all text-ink">{g.example}</code>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* TAB 5: Security & Troubleshooting */}
        {activeTab === 'security' && (
          <div className="anim-fade-in space-y-4">
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              <div className="rounded-xl border border-[var(--status-warn-border)] bg-[var(--status-warn-soft)] p-3 text-[var(--status-warn)] space-y-1">
                <div className="flex items-center gap-1.5 font-semibold">
                  <ShieldAlert className="h-4 w-4 shrink-0" />
                  <span>Không mở RTSP (554) & FTP thường ra Internet</span>
                </div>
                <p className="text-[11px] leading-relaxed">
                  Luôn chạy RTSP Bridge trong mạng LAN hoặc dùng <strong>Tailscale / WireGuard VPN</strong> hoặc <strong>FTPS Explicit (cổng 2121)</strong> khi gửi ảnh từ xa về Cloud VPS.
                </p>
              </div>
              <div className="rounded-xl border border-line bg-subtle p-3 text-ink space-y-1">
                <div className="flex items-center gap-1.5 font-semibold">
                  <ShieldCheck className="h-4 w-4 shrink-0 text-[var(--status-safe)]" />
                  <span>Codec H.264 & Quy trình test VLC / ODM</span>
                </div>
                <p className="text-[11px] text-muted leading-relaxed">
                  Đặt IP tĩnh cho camera → chỉnh Sub-stream sang <strong>H.264</strong> → test bằng <strong>VLC</strong> hoặc <strong>ONVIF Device Manager</strong> trước khi vẽ vùng cấm trên HomeGuard.
                </p>
              </div>
            </div>

            <div className="space-y-2">
              <h4 className="font-semibold text-ink">Bảng xử lý sự cố tiếng Việt</h4>
              <div className="overflow-x-auto rounded-xl border border-line">
                <table className="w-full min-w-[540px] text-left text-[11px]">
                  <thead className="border-b border-line bg-subtle font-semibold text-ink">
                    <tr>
                      <th className="py-2 px-3">Lỗi gặp phải</th>
                      <th className="py-2 px-3">Nguyên nhân</th>
                      <th className="py-2 px-3">Cách khắc phục</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {TROUBLESHOOT_ROWS.map(([err, cause, fix], i) => (
                      <tr key={i} className="bg-surface align-top">
                        <td className="py-2 px-3 font-semibold text-ink">{err}</td>
                        <td className="py-2 px-3 text-muted">{cause}</td>
                        <td className="py-2 px-3 text-ink">{fix}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
