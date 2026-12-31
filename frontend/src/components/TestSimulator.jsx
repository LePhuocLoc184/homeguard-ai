import React, { useState, useRef, useEffect, useCallback } from 'react';
import {
  UploadCloud,
  Send,
  AlertTriangle,
  CheckCircle2,
  Video,
  VideoOff,
  Camera,
} from 'lucide-react';
import { api } from '../api/client';

const LEVEL_BADGE = {
  GREEN: 'border-[#34D399]/50 bg-[#ECFDF5] text-[#065F46] dark:bg-[#34D399]/15 dark:text-[#6EE7B7]',
  YELLOW: 'border-[#FACC15]/60 bg-[#FEFCE8] text-[#854D0E] dark:bg-[#FACC15]/15 dark:text-[#FDE047]',
  RED: 'border-[#E95D3A]/45 bg-[#FEF2F2] text-[#991B1B] dark:bg-[#E95D3A]/20 dark:text-[#FCA5A5]',
};

export default function TestSimulator({ cameras = [], onEventCreated, initialCameraId = '', telegramHidden = true }) {
  const [fallbackCameras, setFallbackCameras] = useState([]);
  const effectiveCameras = cameras.length > 0 ? cameras : fallbackCameras;
  const [modeTab, setModeTab] = useState('webcam'); // 'upload' | 'webcam'
  const [selectedCameraId, setSelectedCameraId] = useState(
    initialCameraId || effectiveCameras[0]?.id || ''
  );

  useEffect(() => {
    if (cameras.length > 0) return;
    let active = true;
    api
      .listCameras()
      .then((list) => {
        if (active && Array.isArray(list)) setFallbackCameras(list);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [cameras.length]);

  useEffect(() => {
    if (initialCameraId && effectiveCameras.some((c) => c.id === initialCameraId)) {
      setSelectedCameraId(initialCameraId);
    }
  }, [initialCameraId, effectiveCameras]);

  // Upload state
  const [file, setFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState('');
  const [dragActive, setDragActive] = useState(false);

  // Webcam state
  const [webcamActive, setWebcamActive] = useState(false);
  const [autoMonitor, setAutoMonitor] = useState(false);
  const [motionSensitivity, setMotionSensitivity] = useState(18);
  const [motionCooldown, setMotionCooldown] = useState(5);
  const [heartbeatSec, setHeartbeatSec] = useState(0);
  const [motionScore, setMotionScore] = useState(0);
  const [forceAnalyze, setForceAnalyze] = useState(true);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState(null);

  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const prevFrameRef = useRef(null);
  const lastAutoSendRef = useRef(0);
  const lastHeartbeatRef = useRef(0);
  const blobUrlRef = useRef('');

  useEffect(() => {
    return () => {
      if (blobUrlRef.current) URL.revokeObjectURL(blobUrlRef.current);
    };
  }, []);

  const effectiveCameraId = effectiveCameras.some((c) => c.id === selectedCameraId)
    ? selectedCameraId
    : effectiveCameras[0]?.id || '';

  const stopWebcam = useCallback(() => {
    setAutoMonitor(false);
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    prevFrameRef.current = null;
    setWebcamActive(false);
  }, []);

  useEffect(() => {
    return () => stopWebcam();
  }, [stopWebcam]);

  const startWebcam = async () => {
    setError('');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true });
      streamRef.current = stream;
      setWebcamActive(true);
      setTimeout(() => {
        if (videoRef.current) videoRef.current.srcObject = stream;
      }, 50);
    } catch (err) {
      setError(`Không thể truy cập webcam: ${err.message}`);
    }
  };

  const sendCanvasFrame = useCallback(
    async (sourceLabel = 'webcam') => {
      const video = videoRef.current;
      if (!video || video.videoWidth === 0 || !effectiveCameraId) return;

      const canvas = document.createElement('canvas');
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext('2d').drawImage(video, 0, 0);

      setLoading(true);
      setError('');
      canvas.toBlob(
        async (blob) => {
          if (!blob) {
            setLoading(false);
            return;
          }
          const imgFile = new File([blob], `webcam_${Date.now()}.jpg`, {
            type: 'image/jpeg',
          });
          try {
            const res = await api.ingestSnapshot(
              effectiveCameraId,
              imgFile,
              sourceLabel,
              forceAnalyze
            );
            setResult(res);
            if (onEventCreated) await onEventCreated();
          } catch (err) {
            setError(err.message);
          } finally {
            setLoading(false);
          }
        },
        'image/jpeg',
        0.9
      );
    },
    [effectiveCameraId, forceAnalyze, onEventCreated]
  );

  // Motion Gate + optional Heartbeat loop
  useEffect(() => {
    if (!webcamActive || (!autoMonitor && heartbeatSec <= 0)) return;

    const tinyCanvas = document.createElement('canvas');
    tinyCanvas.width = 160;
    tinyCanvas.height = 120;
    const ctx = tinyCanvas.getContext('2d', { willReadFrequently: true });

    const timer = setInterval(() => {
      const video = videoRef.current;
      if (!video || video.videoWidth === 0 || loading) return;

      const now = Date.now();

      if (heartbeatSec > 0 && now - lastHeartbeatRef.current >= heartbeatSec * 1000) {
        lastHeartbeatRef.current = now;
        sendCanvasFrame('heartbeat');
        return;
      }

      if (!autoMonitor) return;

      ctx.drawImage(video, 0, 0, 160, 120);
      const curr = ctx.getImageData(0, 0, 160, 120).data;

      if (prevFrameRef.current) {
        let diffSum = 0;
        const prev = prevFrameRef.current;
        for (let i = 0; i < curr.length; i += 16) {
          diffSum +=
            Math.abs(curr[i] - prev[i]) +
            Math.abs(curr[i + 1] - prev[i + 1]) +
            Math.abs(curr[i + 2] - prev[i + 2]);
        }
        const avgDiff = Math.round(diffSum / (curr.length / 16) / 3);
        setMotionScore(avgDiff);

        const threshold = Math.max(4, 42 - motionSensitivity);
        if (
          avgDiff >= threshold &&
          now - lastAutoSendRef.current >= motionCooldown * 1000
        ) {
          lastAutoSendRef.current = now;
          sendCanvasFrame('webcam-motion');
        }
      }
      prevFrameRef.current = new Uint8ClampedArray(curr);
    }, 500);

    return () => clearInterval(timer);
  }, [
    webcamActive,
    autoMonitor,
    motionSensitivity,
    motionCooldown,
    heartbeatSec,
    loading,
    sendCanvasFrame,
  ]);

  const handleFilePick = (picked) => {
    if (!picked) return;
    if (blobUrlRef.current) URL.revokeObjectURL(blobUrlRef.current);
    const url = URL.createObjectURL(picked);
    blobUrlRef.current = url;
    setFile(picked);
    setResult(null);
    setError('');
    setPreviewUrl(url);
  };

  const handleRunUploadTest = async () => {
    if (!effectiveCameraId || !file) return;
    setLoading(true);
    setError('');
    try {
      const res = await api.ingestSnapshot(
        effectiveCameraId,
        file,
        'simulator',
        forceAnalyze
      );
      setResult(res);
      if (onEventCreated) await onEventCreated();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      <div className="lg:col-span-5 rounded-2xl border border-line bg-surface p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-ink">Test Simulator</h2>
          <div className="flex rounded-[10px] border border-line bg-subtle p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setModeTab('webcam')}
              className={`min-h-[38px] sm:min-h-[30px] rounded-[8px] px-2.5 py-1 font-medium ${
                modeTab === 'webcam'
                  ? 'bg-surface text-ink shadow-sm border border-line font-semibold'
                  : 'text-muted hover:text-ink'
              }`}
            >
              Webcam trực tiếp
            </button>
            <button
              type="button"
              onClick={() => {
                stopWebcam();
                setModeTab('upload');
              }}
              className={`min-h-[38px] sm:min-h-[30px] rounded-[8px] px-2.5 py-1 font-medium ${
                modeTab === 'upload'
                  ? 'bg-surface text-ink shadow-sm border border-line font-semibold'
                  : 'text-muted hover:text-ink'
              }`}
            >
              Upload ảnh
            </button>
          </div>
        </div>

        <div>
          <label className="mb-1 block text-xs font-medium text-muted">
            Chọn Camera đích
          </label>
          <select
            value={effectiveCameraId}
            onChange={(e) => setSelectedCameraId(e.target.value)}
            className="w-full rounded-lg border border-line bg-elevated px-3 py-2 text-sm text-ink"
          >
            {effectiveCameras.length === 0 ? (
              <option value="">-- Chưa có camera nào (vui lòng tạo ở tab Camera) --</option>
            ) : (
              effectiveCameras.map((cam) => (
                <option key={cam.id} value={cam.id}>
                  {cam.name} ({cam.id}) {cam.is_active ? '' : '[Đã tắt]'}
                </option>
              ))
            )}
          </select>

          <label className="mt-2 flex items-center gap-2 text-xs text-muted">
            <input
              type="checkbox"
              checked={forceAnalyze}
              onChange={(e) => setForceAnalyze(e.target.checked)}
            />
            <span>Luôn chạy AI (bỏ qua Frame-Diff Skip & Rate Limit khi test)</span>
          </label>
        </div>

        {modeTab === 'webcam' ? (
          <div className="space-y-3">
            {!webcamActive ? (
              <button
                type="button"
                disabled={!effectiveCameraId}
                onClick={startWebcam}
                className="flex w-full items-center justify-center gap-2 rounded-[10px] border border-strong bg-subtle py-3 text-sm font-semibold text-ink hover:bg-elevated disabled:opacity-40"
              >
                <Video className="h-4 w-4" />
                <span>Bật Webcam Laptop</span>
              </button>
            ) : (
              <>
                <video
                  ref={videoRef}
                  autoPlay
                  playsInline
                  muted
                  className="max-h-60 w-full rounded-xl border border-line bg-black object-contain"
                />
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={loading}
                    onClick={() => sendCanvasFrame('webcam')}
                    className="flex flex-1 items-center justify-center gap-1.5 rounded-[10px] bg-[var(--btn-primary-bg)] px-3 py-2 text-sm font-semibold text-[var(--btn-primary-fg)] hover:opacity-90 disabled:opacity-50"
                  >
                    <Camera className="h-4 w-4" />
                    <span>{loading ? 'Đang xử lý...' : 'Chụp & Gửi ngay'}</span>
                  </button>
                  <button
                    type="button"
                    onClick={stopWebcam}
                    className="inline-flex items-center gap-1 rounded-[10px] border border-[#E95D3A]/40 bg-[#FEF2F2] px-3 py-2 text-xs font-medium text-[#991B1B] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5]"
                  >
                    <VideoOff className="h-4 w-4" />
                    <span>Tắt</span>
                  </button>
                </div>

                <div className="rounded-xl border border-line bg-elevated p-3 space-y-2.5 text-xs">
                  <label className="flex items-center justify-between font-medium text-ink">
                    <span>Giám sát tự động (Motion Gate)</span>
                    <input
                      type="checkbox"
                      checked={autoMonitor}
                      onChange={(e) => setAutoMonitor(e.target.checked)}
                    />
                  </label>

                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <span className="text-muted tabular-nums">
                        Độ nhạy ({motionSensitivity}) • Mức: {motionScore}
                      </span>
                      <input
                        type="range"
                        min="5"
                        max="38"
                        value={motionSensitivity}
                        onChange={(e) => setMotionSensitivity(Number(e.target.value))}
                        className="w-full"
                      />
                    </div>
                    <div>
                      <span className="text-muted">Cooldown gửi (s)</span>
                      <input
                        type="number"
                        min="2"
                        max="120"
                        value={motionCooldown}
                        onChange={(e) => setMotionCooldown(Number(e.target.value))}
                        className="mt-0.5 w-full rounded border border-line bg-canvas px-2 py-1 text-ink tabular-nums"
                      />
                    </div>
                  </div>

                  <div>
                    <span className="text-muted">
                      Heartbeat định kỳ (giây, 0 = tắt, dùng test F05)
                    </span>
                    <input
                      type="number"
                      min="0"
                      max="3600"
                      value={heartbeatSec}
                      onChange={(e) => setHeartbeatSec(Number(e.target.value))}
                      className="mt-0.5 w-full rounded border border-line bg-canvas px-2 py-1 text-ink tabular-nums"
                    />
                  </div>
                </div>
              </>
            )}
          </div>
        ) : (
          <div className="space-y-3">
            <label
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                handleFilePick(e.dataTransfer.files?.[0]);
              }}
              className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed p-6 text-center transition ${
                dragActive
                  ? 'border-ink bg-elevated'
                  : 'border-strong bg-subtle hover:border-ink/50'
              }`}
            >
              <UploadCloud className="mb-2 h-8 w-8 text-muted" />
              <span className="text-sm font-medium text-ink">
                {file ? file.name : 'Kéo-thả ảnh vào đây hoặc bấm để chọn'}
              </span>
              <input
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => handleFilePick(e.target.files?.[0])}
              />
            </label>

            {previewUrl && !result && (
              <img
                src={previewUrl}
                alt="Preview"
                className="max-h-48 w-full rounded-xl border border-line bg-black object-contain"
              />
            )}

            <button
              type="button"
              disabled={loading || !effectiveCameraId || !file}
              onClick={handleRunUploadTest}
              className="flex min-h-[44px] w-full items-center justify-center gap-2 rounded-[10px] bg-[var(--btn-primary-bg)] px-4 py-2.5 text-sm font-semibold text-[var(--btn-primary-fg)] hover:opacity-90 disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
              <span>{loading ? 'Đang chạy YOLO + Face + Vision...' : 'Gửi ảnh giả lập'}</span>
            </button>
          </div>
        )}

        {error && (
          <div className="flex items-center gap-2 rounded-lg border border-[#E95D3A]/45 bg-[#FEF2F2] px-3 py-2 text-xs text-[#991B1B] dark:bg-[#E95D3A]/15 dark:text-[#FCA5A5]">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}
      </div>

      <div className="lg:col-span-7 rounded-2xl border border-line bg-surface p-4">
        <h2 className="mb-3 text-base font-semibold text-ink">
          Kết quả AI Pipeline (ROI + YOLO + Face ID + Vision LLM)
        </h2>

        {!result ? (
          <div className="flex h-64 items-center justify-center rounded-xl border border-dashed border-line bg-elevated/60 px-4 text-center text-sm text-muted">
            {telegramHidden
              ? 'Kết quả bounding box, vùng ROI, khuôn mặt, mô tả tiếng Việt và thông báo Web sẽ hiển thị tại đây.'
              : 'Kết quả bounding box, vùng ROI, khuôn mặt, mô tả tiếng Việt và Telegram sẽ hiển thị tại đây.'}
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="inline-flex items-center gap-1 rounded-full border border-line bg-elevated px-2.5 py-1 text-ink">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                {result.status.toUpperCase()}
              </span>
              {result.event && (
                <>
                  <span
                    className={`rounded-full border px-2.5 py-1 font-semibold ${
                      LEVEL_BADGE[result.event.alert_level] || LEVEL_BADGE.GREEN
                    }`}
                  >
                    {result.event.alert_level}
                  </span>
                  {result.event.fall_detected && (
                    <span className="rounded-full border border-[#E95D3A]/50 bg-[#FEF2F2] px-2.5 py-1 font-semibold text-[#991B1B] dark:bg-[#E95D3A]/20 dark:text-[#FCA5A5]">
                      ⚠️ NGHI VẤN TÉ NGÃ ({Math.round((result.event.fall_confidence || 0) * 100)}%)
                    </span>
                  )}
                  <span className="rounded-full border border-line bg-elevated px-2.5 py-1 text-ink tabular-nums">
                    Người trong ROI: {result.event.person_count}
                  </span>
                  {!telegramHidden && (
                    <span className="rounded-full border border-line bg-elevated px-2.5 py-1 text-ink">
                      Telegram: {result.event.telegram_sent ? 'Đã gửi' : 'Không gửi'}
                    </span>
                  )}
                </>
              )}
            </div>

            <p className="text-xs text-muted">{result.message}</p>

            {result.event?.ai_description && (
              <div className="rounded-xl border border-line bg-subtle px-3 py-2 text-xs text-ink">
                <strong>Mô tả AI ({result.event.vision_provider}):</strong>{' '}
                {result.event.ai_description}
                {result.event.fall_reason_vi ? ` • Té ngã: ${result.event.fall_reason_vi}` : ''}
              </div>
            )}

            {result.event?.matched_faces?.length > 0 && (
              <div className="flex flex-wrap gap-1.5 text-xs">
                {result.event.matched_faces.map((mf, i) => (
                  <span
                    key={i}
                    className="rounded-lg border border-line bg-elevated px-2.5 py-1 text-ink tabular-nums"
                  >
                    {mf.name || 'Chưa rõ'} ({mf.trust_level}) • {mf.reason}
                    {mf.similarity !== undefined ? ` • sim=${mf.similarity}` : ''}
                  </span>
                ))}
              </div>
            )}

            {result.event?.annotated_image_url && (
              <img
                src={result.event.annotated_image_url}
                alt="AI Annotated Result"
                className="max-h-96 w-full rounded-xl border border-line bg-black object-contain"
              />
            )}
          </div>
        )}
      </div>
    </div>
  );
}
