import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  CheckCircle2,
  Copy,
  Crosshair,
  Eye,
  EyeOff,
  HelpCircle,
  KeyRound,
  Lock,
  Pentagon,
  Play,
  Printer,
  Radio,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Video,
  Wrench,
} from 'lucide-react';
import Button from './ui/Button';
import Badge from './ui/Badge';
import Modal from './ui/Modal';
import CameraBrandsGuideModal from './CameraBrandsGuideModal';
import {
  CAMERA_BRANDS,
  CONNECTION_MODES,
  buildCameraOutputs,
  translateConnectionError,
} from '../data/cameraBrands';
import { getGlossaryById, getMethodDoc } from '../data/cameraConnectionDocs';
import { formatDateTimeVN, parseServerDate } from '../utils/datetime';

const STEP_LABELS = [
  { id: 1, title: 'Chọn hãng & kiểu' },
  { id: 2, title: 'Điền thông số' },
  { id: 3, title: 'Kiểm tra' },
  { id: 4, title: 'Hoàn tất' },
];

function HelpTipButton({ termId, activeTip, onToggle }) {
  const item = getGlossaryById(termId);
  if (!item) return null;
  const open = activeTip === termId;
  return (
    <span className="inline-flex items-center">
      <button
        type="button"
        onClick={(e) => {
          e.preventDefault();
          e.stopPropagation();
          onToggle(open ? '' : termId);
        }}
        aria-expanded={open}
        aria-label={`Giải thích ${item.term}`}
        title={`Giải thích ${item.term}`}
        className={`ml-1.5 inline-flex h-7 w-7 sm:h-5 sm:w-5 items-center justify-center rounded-full border text-[11px] transition-colors ${
          open
            ? 'border-accent bg-accent text-accent-fg'
            : 'border-line bg-surface text-muted hover:border-accent-border hover:text-accent-text'
        }`}
      >
        <HelpCircle className="h-3.5 w-3.5" />
      </button>
    </span>
  );
}

function HelpTipBanner({ termId, activeTip, onClose }) {
  if (!activeTip || activeTip !== termId) return null;
  const item = getGlossaryById(termId);
  if (!item) return null;
  return (
    <div className="anim-fade-in rounded-xl border border-accent-border bg-accent-soft/45 px-3 py-2 text-[11px] space-y-1">
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold text-accent-text">{item.term}</span>
        <button
          type="button"
          onClick={onClose}
          className="text-[11px] font-medium text-muted hover:text-ink"
        >
          Đóng
        </button>
      </div>
      <p className="text-ink leading-relaxed">{item.plainMeaning}</p>
      <p className="text-muted leading-relaxed">{item.whyItMatters}</p>
    </div>
  );
}

export default function CameraSetupWizard({
  cameras = [],
  selectedCamera = null,
  onSelectCamera,
  connectionMode = 'ftp',
  onChangeConnectionMode,
  revealedSecrets = {},
  onToggleRevealSecret,
  onUnlockSecrets,
  onRotateFriendlyFtp,
  onRefresh,
  lastConnectionEvent = null,
  onOpenSimulator,
  onOpenRoi,
  onSetReference,
  onDone,
}) {
  const [step, setStep] = useState(1);
  const [brandId, setBrandId] = useState('dahua');
  const [ip, setIp] = useState('192.168.1.100');
  const [port, setPort] = useState(554);
  const [channel, setChannel] = useState(1);
  const [username, setUsername] = useState('admin');
  const [password, setPassword] = useState('');
  const [showRtspPass, setShowRtspPass] = useState(false);
  const [hidePassInExport, setHidePassInExport] = useState(false);
  const [copiedKey, setCopiedKey] = useState('');
  const [guideOpen, setGuideOpen] = useState(false);
  const [guideInitialTab, setGuideInitialTab] = useState('methods');
  const [openTipId, setOpenTipId] = useState('');

  const openGuideAt = (tabId = 'methods') => {
    setGuideInitialTab(tabId);
    setGuideOpen(true);
  };

  // Step 4 safety checklist & printable sign state
  const [checks, setChecks] = useState({
    staticIp: false,
    privacyMask: false,
    privacyNotice: false,
  });
  const [signModalOpen, setSignModalOpen] = useState(false);
  const [signOwner, setSignOwner] = useState('Gia đình / Cửa hàng');
  const [signPhone, setSignPhone] = useState('');

  const wizardCam = selectedCamera || cameras[0] || null;
  const wConn = wizardCam?.connection_info || null;
  const wShow = wizardCam ? Boolean(revealedSecrets[wizardCam.id]) : false;
  const browserOrigin =
    typeof window !== 'undefined' ? window.location.origin : 'http://localhost:8000';
  const browserHost =
    typeof window !== 'undefined' ? window.location.hostname : 'localhost';
  const browserPort =
    typeof window !== 'undefined' && window.location.port ? `:${window.location.port}` : '';
  const browserProto =
    typeof window !== 'undefined' ? window.location.protocol : 'http:';

  const [serverHostMode, setServerHostMode] = useState(() =>
    browserHost.endsWith('.ts.net')
      ? 'tailscale'
      : browserHost === 'localhost' || browserHost === '127.0.0.1'
        ? 'localhost'
        : 'lan'
  );
  const [customServerHost, setCustomServerHost] = useState(() => {
    if (browserHost && browserHost !== 'localhost' && browserHost !== '127.0.0.1') {
      return browserHost;
    }
    return '192.168.1.50';
  });

  const effectiveServerHost =
    serverHostMode === 'localhost'
      ? 'localhost'
      : (customServerHost || '').trim() || browserHost || 'localhost';

  const effectiveServerOrigin =
    serverHostMode === 'tailscale'
      ? `https://${effectiveServerHost}`
      : serverHostMode === 'localhost'
        ? `${browserProto}//localhost${browserPort || ':8000'}`
        : `http://${effectiveServerHost}${browserPort || ':8000'}`;

  const effectiveFtpHost =
    serverHostMode === 'localhost'
      ? wConn?.ftp_host || 'localhost'
      : effectiveServerHost;
  const tokenPreview =
    wConn && wShow && wConn.secrets_unlocked ? wConn.ingest_token : '<INGEST_TOKEN>';

  const activeBrand = useMemo(
    () => CAMERA_BRANDS.find((b) => b.id === brandId) || CAMERA_BRANDS[0],
    [brandId]
  );

  const outputs = useMemo(
    () =>
      buildCameraOutputs({
        brandId,
        connectionMode,
        cameraId: wizardCam?.id || 'cam_cong_truoc',
        ip,
        port,
        channel,
        username,
        password,
        hidePassword: hidePassInExport,
        origin: effectiveServerOrigin,
        tokenPreview,
      }),
    [
      brandId,
      connectionMode,
      wizardCam?.id,
      ip,
      port,
      channel,
      username,
      password,
      hidePassInExport,
      effectiveServerOrigin,
      tokenPreview,
    ]
  );

  const handleCopy = async (key, val) => {
    try {
      await navigator.clipboard.writeText(String(val));
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(''), 1500);
    } catch {
      // clipboard unavailable
    }
  };

  const handlePickBrand = (b) => {
    setBrandId(b.id);
    setPort(b.defaultPort || 554);
    setUsername(b.defaultUser ?? 'admin');
    if (onChangeConnectionMode && b.recommendedMode) {
      onChangeConnectionMode(wizardCam?.id || null, b.recommendedMode);
    }
  };

  // Live SSE / DB diagnostic status (respects real timestamp staleness & offline state)
  const liveEvt =
    wizardCam && lastConnectionEvent && lastConnectionEvent.camera_id === wizardCam.id
      ? lastConnectionEvent
      : null;
  const liveStatusKey = liveEvt?.status || wizardCam?.last_ingest_status || 'never';
  const liveDetail = liveEvt?.detail || wizardCam?.last_ingest_detail || '';
  const liveFile = liveEvt?.file_name || wizardCam?.last_file_name || '';
  const liveTime = liveEvt?.timestamp || wizardCam?.last_connection_test_at || wizardCam?.last_snapshot_at;
  const nonImgCnt = liveEvt?.ignored_non_image_count ?? wizardCam?.ignored_non_image_count ?? 0;
  const corruptCnt = liveEvt?.rejected_corrupt_count ?? wizardCam?.rejected_corrupt_count ?? 0;
  const badTokCnt = liveEvt?.rejected_bad_token_count ?? wizardCam?.rejected_bad_token_count ?? 0;

  const liveDt = parseServerDate(liveTime);
  const liveAgeMinutes = liveDt ? Math.max(0, Math.floor((Date.now() - liveDt.getTime()) / 60000)) : null;

  const inferLatestSource = () => {
    const src = (liveEvt?.source || '').toUpperCase();
    if (src) return src;
    const f = (liveFile || '').toLowerCase();
    if (f.startsWith('webcam') || f.includes('webcam')) return 'WEBCAM';
    if (f.startsWith('rtsp') || wizardCam?.connection_mode === 'rtsp') return 'RTSP';
    if (wizardCam?.connection_mode === 'http') return 'HTTP';
    if (wizardCam?.connection_mode === 'webcam') return 'WEBCAM';
    if (wizardCam?.connection_mode === 'ftp') return 'FTP';
    return '';
  };
  const latestSource = inferLatestSource();
  const translated = translateConnectionError(liveStatusKey, liveDetail, {
    isOffline: Boolean(wizardCam?.is_offline),
    ageMinutes: liveAgeMinutes,
    latestSource,
  });

  const CopyRow = ({ label, value, copyId, badgeText, badgeTone = 'neutral' }) => (
    <div className="rounded-xl border border-line bg-canvas p-2.5 space-y-1">
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex items-center gap-1.5">
          <span className="text-[11px] font-semibold text-ink">{label}</span>
          {badgeText && <Badge tone={badgeTone}>{badgeText}</Badge>}
        </div>
        <button
          type="button"
          onClick={() => handleCopy(copyId, value)}
          className="pressable inline-flex min-h-[34px] sm:min-h-[26px] items-center gap-1 rounded-lg border border-line bg-subtle px-2 text-[11px] font-medium text-ink hover:border-accent-border"
        >
          {copiedKey === copyId ? (
            <>
              <Check className="anim-scale-in h-3 w-3 text-[var(--status-safe)]" />
              <span className="text-[var(--status-safe)] font-semibold">Đã chép</span>
            </>
          ) : (
            <>
              <Copy className="h-3 w-3" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <code className="block break-all text-[11px] text-muted tabular-nums">{value}</code>
    </div>
  );

  return (
    <div className="space-y-4 text-xs">
      {/* Top Wizard Header + Camera Picker + Prominent Docs Trigger */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-subtle p-2.5">
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <span className="shrink-0 font-semibold text-ink">Camera:</span>
          {cameras.length > 0 ? (
            <select
              value={wizardCam?.id || ''}
              onChange={(e) => onSelectCamera && onSelectCamera(e.target.value)}
              className="min-h-[44px] sm:min-h-[34px] min-w-0 flex-1 rounded-lg border border-line bg-surface px-2.5 text-base sm:text-xs font-medium text-ink"
            >
              {cameras.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.id})
                </option>
              ))}
            </select>
          ) : (
            <span className="truncate text-muted">Chế độ xem nháp (chưa tạo camera)</span>
          )}
        </div>
        <Button
          type="button"
          size="sm"
          variant="subtle"
          onClick={() => openGuideAt(step >= 3 ? 'security' : 'methods')}
          className="border-accent-border bg-accent-soft text-accent-text hover:opacity-90"
        >
          <BookOpen className="h-3.5 w-3.5" />
          <span>Tài liệu kết nối</span>
        </Button>
      </div>

      {/* 4-Step Electric Indigo Progress Bar */}
      <div className="grid grid-cols-4 gap-1.5">
        {STEP_LABELS.map((s) => {
          const active = step === s.id;
          const done = step > s.id;
          return (
            <button
              key={s.id}
              type="button"
              onClick={() => setStep(s.id)}
              className={`pressable flex min-h-[44px] sm:min-h-[40px] flex-col items-center justify-center rounded-xl border px-1.5 py-1 text-center transition-colors ${
                active
                  ? 'border-accent bg-accent text-accent-fg shadow-[var(--shadow-sm)] font-semibold'
                  : done
                    ? 'border-accent-border bg-accent-soft text-accent-text font-medium'
                    : 'border-line bg-surface text-muted hover:text-ink'
              }`}
            >
              <span className="inline-flex items-center gap-1 text-[10px] opacity-90 tabular-nums">
                {done && <Check className="anim-scale-in h-3 w-3" />}
                <span>Bước {s.id}</span>
              </span>
              <span className="truncate max-w-full text-[11px]">{s.title}</span>
            </button>
          );
        })}
      </div>

      {/* STEP 1: Pick Brand & Connection Mode */}
      {step === 1 && (
        <div className="anim-slide-up space-y-4">
          <div className="space-y-2">
            <div className="font-semibold text-ink">1. Chọn hãng camera / thiết bị của bạn</div>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
              {CAMERA_BRANDS.map((b) => {
                const active = brandId === b.id;
                return (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => handlePickBrand(b)}
                    className={`pressable flex min-h-[84px] flex-col justify-between rounded-xl border p-2.5 text-left transition-colors ${
                      active
                        ? 'border-accent bg-accent-soft ring-1 ring-[var(--accent-ring)]'
                        : 'border-line bg-surface hover:border-strong hover:bg-subtle'
                    }`}
                  >
                    <div className="space-y-0.5">
                      <div className="flex items-center justify-between gap-1">
                        <span className={`font-semibold ${active ? 'text-accent-text' : 'text-ink'}`}>
                          {b.name}
                        </span>
                      </div>
                      <div className="truncate text-[10px] text-muted">{b.subtitle}</div>
                    </div>
                    <div className="pt-1.5 space-y-1">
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
                      <p className="line-clamp-2 text-[10px] text-muted leading-snug">{b.summary}</p>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-semibold text-ink">2. Chọn kiểu kết nối về HomeGuard</div>
              <button
                type="button"
                onClick={() => openGuideAt('compare')}
                className="text-[11px] font-semibold text-accent-text hover:underline"
              >
                Không chắc chọn cách nào? So sánh nhanh →
              </button>
            </div>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {CONNECTION_MODES.map((m) => {
                const active = connectionMode === m.id;
                const doc = getMethodDoc(m.id);
                const isRecommended = activeBrand.recommendedMode === m.id;
                const lowFtpSupport =
                  m.id === 'ftp' &&
                  activeBrand.recommendedMode === 'rtsp' &&
                  !['webcam', 'esp32'].includes(activeBrand.id);

                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() =>
                      onChangeConnectionMode &&
                      onChangeConnectionMode(wizardCam?.id || null, m.id)
                    }
                    className={`pressable min-h-[60px] rounded-xl border p-3 text-left transition-colors ${
                      active
                        ? 'border-accent bg-accent-soft text-accent-text ring-1 ring-[var(--accent-ring)]'
                        : 'border-line bg-surface text-muted hover:border-strong hover:text-ink'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span className={`font-semibold ${active ? 'text-accent-text' : 'text-ink'}`}>
                        {m.label}
                      </span>
                      <div className="flex flex-wrap items-center gap-1">
                        {isRecommended && (
                          <Badge tone="safe">Khuyên dùng cho {activeBrand.name}</Badge>
                        )}
                        {lowFtpSupport && (
                          <Badge tone="warn">Ít model hỗ trợ</Badge>
                        )}
                        <Badge tone={active ? 'brand' : 'neutral'}>{doc.shortTag}</Badge>
                      </div>
                    </div>
                    <div className="mt-1 text-[11px] text-muted">{m.desc}</div>
                  </button>
                );
              })}
            </div>

            {/* Dynamic Inline Explanation Card ("Hiểu nhanh: ...") */}
            {(() => {
              const doc = getMethodDoc(connectionMode);
              return (
                <div
                  key={doc.id}
                  className="anim-fade-in rounded-2xl border border-line bg-subtle/70 p-3.5 sm:p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="space-y-0.5 min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs sm:text-sm font-semibold text-ink">
                          Hiểu nhanh: {doc.title}
                        </span>
                      </div>
                      <p className="text-[11px] sm:text-xs text-muted leading-relaxed">
                        {doc.oneLiner}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={() => openGuideAt('compare')}
                        className="inline-flex min-h-[32px] items-center rounded-lg border border-line bg-surface px-2.5 text-[11px] font-medium text-ink hover:border-accent-border hover:text-accent-text"
                      >
                        So sánh cả 4 cách
                      </button>
                      <button
                        type="button"
                        onClick={() => openGuideAt('glossary')}
                        className="inline-flex min-h-[32px] items-center rounded-lg border border-line bg-surface px-2.5 text-[11px] font-medium text-ink hover:border-accent-border hover:text-accent-text"
                      >
                        Từ điển thuật ngữ
                      </button>
                    </div>
                  </div>

                  {/* 4-step Visual Data Flow */}
                  <div className="flex flex-col sm:flex-row sm:items-stretch gap-1.5">
                    {doc.dataFlowSteps.map((st, idx) => (
                      <React.Fragment key={st.label}>
                        <div className="flex-1 rounded-xl border border-line bg-surface px-2.5 py-2">
                          <div className="text-[10px] font-bold text-accent-text tabular-nums">
                            {idx + 1}. {st.label}
                          </div>
                          <div className="mt-0.5 text-[11px] text-muted leading-snug">
                            {st.detail}
                          </div>
                        </div>
                        {idx < doc.dataFlowSteps.length - 1 && (
                          <div className="flex items-center justify-center text-muted py-0.5 sm:py-0">
                            <ArrowDown className="h-3.5 w-3.5 sm:hidden" />
                            <ArrowRight className="hidden sm:block h-3.5 w-3.5 shrink-0" />
                          </div>
                        )}
                      </React.Fragment>
                    ))}
                  </div>

                  {/* 2-Column Pros vs Requirements/Mistakes */}
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                    <div className="rounded-xl border border-line bg-surface p-3 space-y-1.5">
                      <div className="font-semibold text-[var(--status-safe)]">
                        Ưu điểm & Công dụng thực tế
                      </div>
                      <p className="text-[11px] text-ink leading-relaxed">
                        <strong>Phù hợp cho:</strong> {doc.bestFor}
                      </p>
                      <ul className="space-y-1 text-[11px] text-muted">
                        {doc.pros.map((p, idx) => (
                          <li key={idx} className="flex items-start gap-1.5">
                            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--status-safe)]" />
                            <span>{p}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    <div className="rounded-xl border border-line bg-surface p-3 space-y-1.5">
                      <div className="font-semibold text-[var(--status-warn)]">
                        Cần chuẩn bị & Lỗi hay gặp
                      </div>
                      <ul className="space-y-1 text-[11px] text-muted">
                        {doc.requirements.map((r, idx) => (
                          <li key={`r-${idx}`} className="flex items-start gap-1.5">
                            <Wrench className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted" />
                            <span>{r}</span>
                          </li>
                        ))}
                        {doc.commonMistakes.slice(0, 2).map((err, idx) => (
                          <li key={`e-${idx}`} className="flex items-start gap-1.5 text-ink">
                            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--status-warn)]" />
                            <span>{err}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>

                  {/* Compact Security Note */}
                  <div className="flex items-start gap-2 rounded-xl border border-line bg-surface px-3 py-2 text-[11px] text-muted">
                    <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--status-safe)]" />
                    <span>
                      <strong className="text-ink">Bảo mật:</strong> {doc.securityNote}
                    </span>
                  </div>
                </div>
              );
            })()}
          </div>
        </div>
      )}

      {/* STEP 2: Enter Params & Client-Side Config Output */}
      {step === 2 && (
        <div className="space-y-3.5">
          {/* Quick Server Address Selector (IP LAN / localhost / Tailscale) */}
          <div className="rounded-xl border border-line bg-subtle p-3 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center font-semibold text-ink">
                <span>Địa chỉ máy chủ HomeGuard (cho Camera / Script gọi về)</span>
                <HelpTipButton termId="lan_localhost_tailscale" activeTip={openTipId} onToggle={setOpenTipId} />
              </span>
              <div className="flex flex-wrap gap-1.5">
                {[
                  ['lan', 'IP LAN'],
                  ['localhost', 'localhost'],
                  ['tailscale', 'Tailscale'],
                ].map(([mId, mLbl]) => (
                  <button
                    key={mId}
                    type="button"
                    onClick={() => {
                      setServerHostMode(mId);
                      if (mId === 'tailscale' && !customServerHost.endsWith('.ts.net')) {
                        setCustomServerHost('loc.tail5ad172.ts.net');
                      } else if (mId === 'lan' && customServerHost.endsWith('.ts.net')) {
                        setCustomServerHost(
                          browserHost && browserHost !== 'localhost' && !browserHost.endsWith('.ts.net')
                            ? browserHost
                            : '192.168.1.50'
                        );
                      }
                    }}
                    className={`min-h-[34px] sm:min-h-[28px] rounded-lg border px-2.5 text-[11px] font-medium ${
                      serverHostMode === mId
                        ? 'border-ink bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)]'
                        : 'border-line bg-surface text-ink'
                    }`}
                  >
                    {mLbl}
                  </button>
                ))}
              </div>
            </div>

            {serverHostMode !== 'localhost' && (
              <input
                type="text"
                value={customServerHost}
                onChange={(e) => setCustomServerHost(e.target.value)}
                placeholder={serverHostMode === 'tailscale' ? 'vd: loc.tail5ad172.ts.net' : 'vd: 192.168.1.50'}
                className="min-h-[40px] sm:min-h-[34px] w-full rounded-lg border border-line bg-surface px-2.5 text-xs text-ink tabular-nums"
              />
            )}

            {wConn?.ftp_public_host_is_local && (
              <div className="flex items-start gap-2 rounded-lg border border-[#FACC15]/60 bg-[#FEFCE8] px-2.5 py-2 text-[11px] text-[#854D0E] dark:bg-[#FACC15]/10 dark:text-[#FDE047]">
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>
                  <code>FTP_PUBLIC_HOST</code> trong <code>.env</code> đang là <strong>{wConn.ftp_host || 'localhost'}:2121</strong> — chỉ chạy được nếu camera/simulator nằm trên cùng máy tính này. Camera thật trong LAN/WAN cần đổi <code>FTP_PUBLIC_HOST</code> sang IP LAN hoặc Tailscale IP rồi restart Docker.
                </span>
              </div>
            )}
            <HelpTipBanner termId="lan_localhost_tailscale" activeTip={openTipId} onClose={() => setOpenTipId('')} />
          </div>

          {brandId !== 'webcam' && brandId !== 'esp32' && (
            <div className="rounded-xl border border-line bg-subtle p-3 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-ink">
                  Thông số camera {activeBrand.name} (xử lý 100% trên trình duyệt)
                </span>
                {outputs.encodedCredsApplied && (
                  <Badge tone="yellow">Đã tự mã hóa ký tự đặc biệt trong URL</Badge>
                )}
              </div>

              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-[11px] text-muted">IP LAN của Camera / NVR</label>
                  <input
                    type="text"
                    value={ip}
                    onChange={(e) => setIp(e.target.value)}
                    placeholder="192.168.1.100"
                    className="min-h-[42px] sm:min-h-[36px] w-full rounded-lg border border-line bg-surface px-2.5 text-xs text-ink tabular-nums"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted">
                    Cổng RTSP {activeBrand.altPorts ? '(554 hoặc 5554)' : ''}
                  </label>
                  <div className="flex items-center gap-1.5">
                    <input
                      type="number"
                      min="1"
                      max="65535"
                      value={port}
                      onChange={(e) => setPort(Number(e.target.value))}
                      className="min-h-[42px] sm:min-h-[36px] flex-1 rounded-lg border border-line bg-surface px-2.5 text-xs text-ink tabular-nums"
                    />
                    {activeBrand.altPorts &&
                      activeBrand.altPorts.map((p) => (
                        <button
                          key={p}
                          type="button"
                          onClick={() => setPort(p)}
                          className={`min-h-[42px] sm:min-h-[36px] rounded-lg border px-2.5 text-xs font-medium tabular-nums ${
                            Number(port) === p
                              ? 'border-ink bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)]'
                              : 'border-line bg-surface text-ink'
                          }`}
                        >
                          {p}
                        </button>
                      ))}
                  </div>
                </div>

                <div>
                  <label className="mb-1 block text-[11px] text-muted">
                    Kênh (Channel) {brandId === 'hikvision' ? `• VD: D${channel} → ${channel}01` : ''}
                  </label>
                  <input
                    type="number"
                    min="1"
                    max="64"
                    value={channel}
                    onChange={(e) => setChannel(Math.max(1, Number(e.target.value) || 1))}
                    className="min-h-[42px] sm:min-h-[36px] w-full rounded-lg border border-line bg-surface px-2.5 text-xs text-ink tabular-nums"
                  />
                </div>

                <div>
                  <label className="mb-1 block text-[11px] text-muted">Tài khoản Camera</label>
                  <input
                    type="text"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder={activeBrand.defaultUser || 'admin'}
                    className="min-h-[42px] sm:min-h-[36px] w-full rounded-lg border border-line bg-surface px-2.5 text-xs text-ink"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block text-[11px] text-muted">
                  Mật khẩu / Safety Code (không gửi lên server, không lưu localStorage)
                </label>
                <div className="relative flex items-center">
                  <input
                    type={showRtspPass ? 'text' : 'password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Nhập mật khẩu để sinh RTSP URL..."
                    autoComplete="off"
                    className="min-h-[42px] sm:min-h-[36px] w-full rounded-lg border border-line bg-surface pl-2.5 pr-10 text-xs text-ink"
                  />
                  <button
                    type="button"
                    onClick={() => setShowRtspPass((v) => !v)}
                    aria-label={showRtspPass ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                    className="absolute right-1 flex h-9 w-9 items-center justify-center text-muted hover:text-ink"
                  >
                    {showRtspPass ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>

              {/* Brand-specific password warning */}
              <div className="flex items-start gap-2 rounded-lg border border-[#FACC15]/60 bg-[#FEFCE8] px-2.5 py-2 text-[11px] text-[#854D0E] dark:bg-[#FACC15]/10 dark:text-[#FDE047]">
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>{activeBrand.passwordWarning}</span>
              </div>
            </div>
          )}

          {/* RTSP Stream Outputs */}
          {(connectionMode === 'rtsp' || outputs.subUrl) && brandId !== 'esp32' && brandId !== 'webcam' && (
            <div className="rounded-xl border border-line bg-subtle p-3 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex flex-wrap items-center font-semibold text-ink">
                  <span>RTSP URL (Khuyên chọn codec H.264 cho Safari iOS &amp; Bridge)</span>
                  <HelpTipButton termId="sub_vs_main" activeTip={openTipId} onToggle={setOpenTipId} />
                  <HelpTipButton termId="h264" activeTip={openTipId} onToggle={setOpenTipId} />
                  <HelpTipButton termId="url_encoding" activeTip={openTipId} onToggle={setOpenTipId} />
                </span>
                <label className="flex min-h-[32px] items-center gap-1.5 text-[11px] text-muted cursor-pointer">
                  <input
                    type="checkbox"
                    checked={hidePassInExport}
                    onChange={(e) => setHidePassInExport(e.target.checked)}
                  />
                  <span>Ẩn mật khẩu khi chụp màn hình</span>
                </label>
              </div>
              <HelpTipBanner termId="sub_vs_main" activeTip={openTipId} onClose={() => setOpenTipId('')} />
              <HelpTipBanner termId="h264" activeTip={openTipId} onClose={() => setOpenTipId('')} />
              <HelpTipBanner termId="url_encoding" activeTip={openTipId} onClose={() => setOpenTipId('')} />

              {outputs.subUrl && (
                <CopyRow
                  label="RTSP Sub-stream"
                  value={outputs.subUrl}
                  copyId="wiz-rtsp-sub"
                  badgeText="Khuyên dùng AI nhẹ CPU"
                  badgeTone="green"
                />
              )}
              {outputs.mainUrl && (
                <CopyRow
                  label="RTSP Main-stream"
                  value={outputs.mainUrl}
                  copyId="wiz-rtsp-main"
                  badgeText="Ảnh bằng chứng rõ nét"
                  badgeTone="neutral"
                />
              )}
              {outputs.rtspVariants.map((v, i) => (
                <CopyRow
                  key={i}
                  label={v.label}
                  value={v.url}
                  copyId={`wiz-rtsp-var-${i}`}
                />
              ))}

              <CopyRow
                label="Lệnh chạy RTSP Bridge (PowerShell)"
                value={outputs.rtspBridgeCmd}
                copyId="wiz-rtsp-cmd"
              />
              <CopyRow
                label="JSON mẫu cho simulator/rtsp_cameras.json (an toàn, không chứa mật khẩu)"
                value={outputs.rtspBridgeJson}
                copyId="wiz-rtsp-json"
              />
            </div>
          )}

          {/* FTP / FTPS Info Box (Sudo-gated secrets) */}
          {connectionMode === 'ftp' && wConn && (
            <div className="rounded-xl border border-line bg-subtle p-3 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <span className="inline-flex flex-wrap items-center font-semibold text-ink">
                  <span>Thông số FTP / FTPS nhập vào {activeBrand.name}</span>
                  <HelpTipButton termId="sftp" activeTip={openTipId} onToggle={setOpenTipId} />
                  <HelpTipButton termId="passive_ports" activeTip={openTipId} onToggle={setOpenTipId} />
                </span>
                <div className="flex flex-wrap items-center gap-1.5">
                  {wConn.secrets_unlocked ? (
                    <Button
                      size="xs"
                      variant="ghost"
                      type="button"
                      onClick={() => onToggleRevealSecret && onToggleRevealSecret(wizardCam.id)}
                    >
                      {wShow ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                      <span>{wShow ? 'Ẩn' : 'Hiện'}</span>
                    </Button>
                  ) : (
                    <Button
                      size="xs"
                      variant="ghost"
                      type="button"
                      onClick={() => onUnlockSecrets && onUnlockSecrets(wizardCam.id)}
                    >
                      <Lock className="h-3.5 w-3.5" />
                      <span>Mở Sudo xem mật khẩu</span>
                    </Button>
                  )}
                  <Button
                    size="xs"
                    variant="secondary"
                    type="button"
                    onClick={() => onRotateFriendlyFtp && onRotateFriendlyFtp(wizardCam.id)}
                  >
                    <KeyRound className="h-3.5 w-3.5" />
                    <span>Tạo mật khẩu FTP an toàn</span>
                  </Button>
                </div>
              </div>

              {wConn.ftp_public_host_is_local && (
                <div className="flex items-start gap-2 rounded-lg border border-[#FACC15]/60 bg-[#FEFCE8] px-2.5 py-2 text-[11px] text-[#854D0E] dark:bg-[#FACC15]/10 dark:text-[#FDE047]">
                  <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>
                    <code>FTP_PUBLIC_HOST</code> đang là <strong>{wConn.ftp_host || 'localhost'}</strong>. Hãy đổi sang IP LAN máy chủ (vd <strong>{browserHost}</strong>) hoặc IP VPN trong <code>.env</code> để Passive Mode không bị timeout.
                  </span>
                </div>
              )}
              <HelpTipBanner termId="sftp" activeTip={openTipId} onClose={() => setOpenTipId('')} />
              <HelpTipBanner termId="passive_ports" activeTip={openTipId} onClose={() => setOpenTipId('')} />

              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {[
                  ['FTP Host', effectiveFtpHost, 'wiz-ftp-host', effectiveFtpHost],
                  ['Port (KHÔNG dùng SFTP 22)', String(wConn.ftp_port), 'wiz-ftp-port', String(wConn.ftp_port)],
                  ['Username', wConn.ftp_username, 'wiz-ftp-user', wConn.ftp_username],
                  [
                    'Password',
                    wShow && wConn.secrets_unlocked ? wConn.ftp_password : '••••••••••••',
                    'wiz-ftp-pass',
                    wConn.secrets_unlocked ? wConn.ftp_password : null,
                  ],
                  ['Thư mục gốc (hoặc /ftp_root/...)', wConn.ftp_directory || '/', 'wiz-ftp-dir', '/'],
                  ['Passive Ports (PASV)', wConn.ftp_passive_ports, 'wiz-ftp-pasv', wConn.ftp_passive_ports],
                ].map(([lbl, disp, cKey, cVal]) => (
                  <div
                    key={cKey}
                    className="flex items-center justify-between gap-2 rounded-lg border border-line bg-canvas px-2.5 py-1.5"
                  >
                    <div className="min-w-0">
                      <div className="text-[10px] text-muted">{lbl}</div>
                      <code className="block truncate text-[11px] text-ink tabular-nums">{disp}</code>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        cVal === null
                          ? onUnlockSecrets && onUnlockSecrets(wizardCam.id)
                          : handleCopy(cKey, cVal)
                      }
                      className="flex h-9 w-9 sm:h-7 sm:w-7 shrink-0 items-center justify-center rounded-md text-muted hover:bg-subtle hover:text-ink"
                      title="Copy"
                    >
                      {copiedKey === cKey ? (
                        <Check className="h-3.5 w-3.5 text-[#34D399]" />
                      ) : (
                        <Copy className="h-3.5 w-3.5" />
                      )}
                    </button>
                  </div>
                ))}
              </div>
              {activeBrand.ftpSteps && (
                <p className="text-[11px] text-muted leading-relaxed">
                  <strong>Thao tác trên {activeBrand.name}:</strong> {activeBrand.ftpSteps}
                </p>
              )}
            </div>
          )}

          {/* HTTP Push / ESP32-CAM */}
          {(connectionMode === 'http' || brandId === 'esp32') && (
            <div className="rounded-xl border border-line bg-subtle p-3 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center font-semibold text-ink">
                  <span>HTTP Push Endpoint (`POST /api/ingest/{wizardCam?.id || 'cam_id'}`)</span>
                  <HelpTipButton termId="http_push" activeTip={openTipId} onToggle={setOpenTipId} />
                </span>
                {wizardCam && wConn && !wConn.secrets_unlocked && (
                  <Button
                    size="xs"
                    variant="ghost"
                    type="button"
                    onClick={() => onUnlockSecrets && onUnlockSecrets(wizardCam.id)}
                  >
                    <Lock className="h-3.5 w-3.5" />
                    <span>Mở Sudo lấy Token thật</span>
                  </Button>
                )}
              </div>
              <HelpTipBanner termId="http_push" activeTip={openTipId} onClose={() => setOpenTipId('')} />
              <CopyRow
                label="cURL Multipart (Linux / macOS / Bash)"
                value={outputs.curlMultipart}
                copyId="wiz-http-multi"
              />
              <CopyRow
                label="cURL Raw JPEG (ESP32-CAM / Bash)"
                value={outputs.curlBinary}
                copyId="wiz-http-bin"
              />
              <CopyRow
                label="curl.exe (Windows PowerShell — tránh lỗi alias curl)"
                value={outputs.curlWindowsPs}
                copyId="wiz-http-winps"
              />
            </div>
          )}

          {/* Webcam PC */}
          {(connectionMode === 'webcam' || brandId === 'webcam') && (
            <div className="rounded-xl border border-line bg-subtle p-3 space-y-2.5">
              <div className="font-semibold text-ink">Giả lập qua Webcam Laptop / Điện thoại</div>
              <CopyRow
                label="Lệnh Python Simulator (Motion Gate)"
                value={outputs.webcamCmd}
                copyId="wiz-webcam-cmd"
              />
              {onOpenSimulator && (
                <Button
                  type="button"
                  size="sm"
                  onClick={() => onOpenSimulator(wizardCam?.id || '')}
                  className="w-full"
                >
                  <Play className="h-3.5 w-3.5" />
                  <span>Mở Test Simulator trên trình duyệt</span>
                </Button>
              )}
            </div>
          )}
        </div>
      )}

      {/* STEP 3: Test Connection & Vietnamese Error Translator */}
      {step === 3 && (
        <div className="space-y-3.5">
          <div className="rounded-xl border border-line bg-subtle p-3 space-y-2">
            <div className="flex items-center gap-1.5 font-semibold text-ink">
              <Video className="h-4 w-4 text-muted" />
              <span>Test nhanh bằng VLC / ONVIF Device Manager (trên máy LAN của bạn)</span>
              <HelpTipButton termId="onvif" activeTip={openTipId} onToggle={setOpenTipId} />
            </div>
            <HelpTipBanner termId="onvif" activeTip={openTipId} onClose={() => setOpenTipId('')} />
            <ol className="list-decimal space-y-1 pl-4 text-[11px] text-muted leading-relaxed">
              <li>Đặt IP tĩnh (DHCP Reservation) trên Router cho camera để tránh đổi IP.</li>
              <li>Nếu VLC báo lỗi sai URL, mở <strong>ONVIF Device Manager</strong> → <em>Live Video</em> để đọc chính xác RTSP URL của máy.</li>
              <li>Mở <strong>VLC → Media → Open Network Stream</strong>, dán RTSP Sub-stream từ Bước 2 để kiểm tra lên hình trước.</li>
            </ol>
          </div>

          <div className="rounded-xl border border-line bg-subtle p-3 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 font-semibold text-ink">
                <Radio className="h-4 w-4 text-[#34D399]" />
                <span>Live Listener — Tín hiệu đẩy vào HomeGuard</span>
              </div>
              {onRefresh && (
                <Button type="button" size="xs" variant="secondary" onClick={onRefresh}>
                  <RefreshCw className="h-3 w-3" />
                  <span>Làm mới chẩn đoán</span>
                </Button>
              )}
            </div>

            <div
              className={`rounded-xl border p-2.5 text-xs space-y-1 ${
                translated.tone === 'green'
                  ? 'border-[#34D399]/50 bg-[#ECFDF5] text-[#065F46] dark:bg-[#34D399]/12 dark:text-[#6EE7B7]'
                  : translated.tone === 'red'
                    ? 'border-[#E95D3A]/45 bg-[#FEF2F2] text-[#991B1B] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5]'
                    : translated.tone === 'yellow'
                      ? 'border-[#FACC15]/60 bg-[#FEFCE8] text-[#854D0E] dark:bg-[#FACC15]/10 dark:text-[#FDE047]'
                      : 'border-line bg-surface text-ink'
              }`}
            >
              <div className="font-semibold">{translated.title}</div>
              <p className="text-[11px] leading-relaxed opacity-95">{translated.fix}</p>
            </div>

            <div className="space-y-1 text-[11px] text-muted tabular-nums">
              <div className="flex flex-wrap items-center gap-2">
                <span>
                  Tín hiệu gần nhất:{' '}
                  <strong className="text-ink">
                    {liveTime ? formatDateTimeVN(liveTime) : 'Chưa ghi nhận'}
                    {liveAgeMinutes !== null ? ` (${liveAgeMinutes} phút trước)` : ''}
                  </strong>
                </span>
                {latestSource && <Badge tone="neutral">Nguồn gần nhất: {latestSource}</Badge>}
              </div>
              {liveFile && (
                <div>
                  File mới nhất: <code className="break-all text-ink">{liveFile}</code>
                </div>
              )}
              {liveDetail && (
                <div className="break-words text-ink">Chi tiết hệ thống: {liveDetail}</div>
              )}
              <div className="flex flex-wrap gap-3 pt-0.5 text-[10px]">
                <span>Bỏ qua non-image: <strong className="text-ink">{nonImgCnt}</strong></span>
                <span>Ảnh lỗi: <strong className="text-ink">{corruptCnt}</strong></span>
                <span>Sai token/pass: <strong className="text-ink">{badTokCnt}</strong></span>
              </div>
            </div>

            {onOpenSimulator && wizardCam && (
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => onOpenSimulator(wizardCam.id)}
                className="w-full"
              >
                <Play className="h-3.5 w-3.5" />
                <span>Mở Test Simulator gửi ảnh thử ngay</span>
              </Button>
            )}
          </div>
        </div>
      )}

      {/* STEP 4: Safety Checklist & Finish */}
      {step === 4 && (
        <div className="space-y-3.5">
          <div className="rounded-xl border border-line bg-subtle p-3 space-y-2.5">
            <div className="font-semibold text-ink">Xác nhận an toàn trước khi vận hành 24/7</div>

            <label className="flex min-h-[40px] cursor-pointer items-start gap-2.5 text-xs text-ink">
              <input
                type="checkbox"
                checked={checks.staticIp}
                onChange={(e) => setChecks((c) => ({ ...c, staticIp: e.target.checked }))}
                className="mt-0.5 h-4 w-4 shrink-0"
              />
              <span>
                Đã đặt <strong>IP tĩnh (DHCP Reservation)</strong> cho camera và{' '}
                <strong>KHÔNG mở cổng RTSP 554</strong> ra Internet công khai (nếu xem từ xa dùng Tailscale / WireGuard VPN hoặc FTPS).
              </span>
            </label>

            <label className="flex min-h-[40px] cursor-pointer items-start gap-2.5 text-xs text-ink">
              <input
                type="checkbox"
                checked={checks.privacyMask}
                onChange={(e) => setChecks((c) => ({ ...c, privacyMask: e.target.checked }))}
                className="mt-0.5 h-4 w-4 shrink-0"
              />
              <span>
                Đã biết cách vào <strong>Zone Studio</strong> vẽ <strong>Privacy Mask (che đen vĩnh viễn)</strong> lên cửa sổ/cổng nhà hàng xóm hoặc góc riêng tư trước khi lưu ảnh.
              </span>
            </label>

            <label className="flex min-h-[40px] cursor-pointer items-start gap-2.5 text-xs text-ink">
              <input
                type="checkbox"
                checked={checks.privacyNotice}
                onChange={(e) => setChecks((c) => ({ ...c, privacyNotice: e.target.checked }))}
                className="mt-0.5 h-4 w-4 shrink-0"
              />
              <span>
                <em>(Cho cửa hàng / nơi có nhân viên, người giúp việc)</em> Đã lưu ý thông báo rõ khu vực có camera an ninh theo quy định quyền riêng tư.
              </span>
            </label>
          </div>

          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => setSignModalOpen(true)}
            className="w-full"
          >
            <Printer className="h-4 w-4" />
            <span>In / tải mẫu biển cảnh báo camera AI (A4/A5)</span>
          </Button>

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {onOpenRoi && wizardCam && (
              <Button
                type="button"
                size="sm"
                variant="primary"
                onClick={() => onOpenRoi(wizardCam)}
              >
                <Pentagon className="h-3.5 w-3.5" />
                <span>Mở Zone Studio</span>
              </Button>
            )}
            {onSetReference && wizardCam && (
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => onSetReference(wizardCam.id)}
              >
                <Crosshair className="h-3.5 w-3.5" />
                <span>Đặt góc chuẩn</span>
              </Button>
            )}
            {onDone && (
              <Button
                type="button"
                size="sm"
                variant="secondary"
                className="sm:col-span-2"
                onClick={onDone}
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                <span>Quay lại danh sách Camera</span>
              </Button>
            )}
          </div>
        </div>
      )}

      {/* Footer Prev / Next */}
      <div className="flex items-center justify-between gap-2 border-t border-line pt-3">
        {step <= 1 && onDone ? (
          <Button type="button" size="sm" variant="secondary" onClick={onDone}>
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Danh sách camera</span>
          </Button>
        ) : (
          <Button
            type="button"
            size="sm"
            variant="secondary"
            disabled={step <= 1}
            onClick={() => setStep((s) => Math.max(1, s - 1))}
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Quay lại</span>
          </Button>
        )}
        <span className="text-[11px] text-muted tabular-nums">Bước {step} / 4</span>
        <Button
          type="button"
          size="sm"
          variant="primary"
          disabled={step >= 4}
          onClick={() => setStep((s) => Math.min(4, s + 1))}
        >
          <span>Tiếp tục</span>
          <ArrowRight className="h-3.5 w-3.5" />
        </Button>
      </div>

      <CameraBrandsGuideModal
        open={guideOpen}
        onClose={() => setGuideOpen(false)}
        initialTab={guideInitialTab}
        onSelectMode={(nextMode) =>
          onChangeConnectionMode &&
          onChangeConnectionMode(wizardCam?.id || null, nextMode)
        }
      />

      {/* Printable Camera Privacy Notice Modal */}
      {signModalOpen && (
        <Modal
          title="Mẫu biển thông báo Camera An ninh AI"
          subtitle="Điền tên gia đình / cửa hàng và SĐT liên hệ rồi bấm In (hỗ trợ khổ A4 / A5)"
          onClose={() => setSignModalOpen(false)}
          maxWidth="max-w-lg"
        >
          <div className="no-print grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-muted">Tên cửa hàng / Gia đình</label>
              <input
                type="text"
                value={signOwner}
                onChange={(e) => setSignOwner(e.target.value)}
                className="min-h-[40px] w-full rounded-xl border border-line bg-elevated px-3 text-xs text-ink"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-muted">SĐT liên hệ (tùy chọn)</label>
              <input
                type="text"
                placeholder="VD: 09xx xxx xxx"
                value={signPhone}
                onChange={(e) => setSignPhone(e.target.value)}
                className="min-h-[40px] w-full rounded-xl border border-line bg-elevated px-3 text-xs text-ink tabular-nums"
              />
            </div>
          </div>

          {/* Printable Sign Card */}
          <div className="print-card rounded-2xl border-2 border-[#111827] bg-white p-6 text-center text-[#111827] space-y-3">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full border-2 border-[#111827]">
              <Video className="h-6 w-6" />
            </div>
            <div className="text-xs font-bold uppercase tracking-[0.12em]">
              THÔNG BÁO AN NINH / SECURITY NOTICE
            </div>
            <h3 className="text-xl font-bold leading-snug">
              KHU VỰC CÓ CAMERA GIÁM SÁT 24/7
            </h3>
            <p className="text-xs leading-relaxed text-[#374151]">
              Nhằm đảm bảo an ninh tài sản và an toàn cho mọi người, khu vực này được trang bị hệ thống camera AI (HomeGuard AI). Hình ảnh chỉ phục vụ mục đích an ninh nội bộ.
            </p>
            <div className="border-t border-[#E5E7EB] pt-3 text-xs font-semibold">
              Đơn vị quản lý: {signOwner || 'Gia đình / Cửa hàng'}
              {signPhone ? ` • Liên hệ: ${signPhone}` : ''}
            </div>
          </div>

          <div className="no-print flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setSignModalOpen(false)}>
              Đóng
            </Button>
            <Button type="button" onClick={() => window.print()}>
              <Printer className="h-4 w-4" />
              <span>In biển cảnh báo</span>
            </Button>
          </div>
        </Modal>
      )}
    </div>
  );
}
