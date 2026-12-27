/* Web Push (VAPID), iPhone PWA capability detection, App Badge sync & subtle Web Audio chime */

export const SOUND_PREF_KEY = 'hg_notif_sound_enabled';

export function getNotifSoundEnabled() {
  try {
    return localStorage.getItem(SOUND_PREF_KEY) === 'true';
  } catch {
    return false;
  }
}

export function setNotifSoundEnabled(enabled) {
  try {
    localStorage.setItem(SOUND_PREF_KEY, enabled ? 'true' : 'false');
  } catch {
    // ignore storage quota errors
  }
}

export function urlBase64ToUint8Array(base64String) {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; i += 1) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

export function detectDeviceContext() {
  if (typeof window === 'undefined' || typeof navigator === 'undefined') {
    return {
      isIOS: false,
      isAndroid: false,
      isStandalonePWA: false,
      isSecureOrigin: false,
      supportsPush: false,
    };
  }
  const ua = navigator.userAgent || '';
  const isIOS =
    /iPad|iPhone|iPod/.test(ua) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const isAndroid = /Android/i.test(ua);
  const isStandalonePWA =
    Boolean(window.matchMedia?.('(display-mode: standalone)')?.matches) ||
    navigator.standalone === true;
  const host = window.location.hostname;
  const isLocal = host === 'localhost' || host === '127.0.0.1';
  const isSecureOrigin = window.location.protocol === 'https:' || isLocal;
  const supportsPush =
    'serviceWorker' in navigator &&
    'PushManager' in window &&
    'Notification' in window;

  return {
    isIOS,
    isAndroid,
    isStandalonePWA,
    isSecureOrigin,
    supportsPush,
  };
}

export function inferPlatform(ctx = detectDeviceContext()) {
  if (ctx.isIOS) return 'ios_pwa';
  if (ctx.isAndroid) return 'android';
  return 'desktop';
}

export function getDefaultDeviceLabel(ctx = detectDeviceContext()) {
  if (ctx.isIOS) return ctx.isStandalonePWA ? 'iPhone (App màn hình chính)' : 'iPhone Safari';
  if (ctx.isAndroid) return 'Android Browser';
  const ua = typeof navigator !== 'undefined' ? navigator.userAgent : '';
  if (/Mac/i.test(ua)) return 'macOS Browser';
  if (/Windows/i.test(ua)) return 'Windows Browser';
  return 'Desktop Browser';
}

export function syncAppBadge(unreadCount) {
  if (typeof document !== 'undefined') {
    const clean = Math.max(0, Number(unreadCount || 0));
    document.title =
      clean > 0
        ? `(${clean}) HomeGuard AI — Security Console`
        : 'HomeGuard AI — Security Console';
  }
  if (typeof navigator !== 'undefined') {
    try {
      const clean = Math.max(0, Number(unreadCount || 0));
      if (clean > 0 && typeof navigator.setAppBadge === 'function') {
        navigator.setAppBadge(clean).catch(() => {});
      } else if (clean === 0 && typeof navigator.clearAppBadge === 'function') {
        navigator.clearAppBadge().catch(() => {});
      }
    } catch {
      // unsupported
    }
  }
}

export function playGentleAlertBeep(severity = 'info') {
  if (!getNotifSoundEnabled()) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    const isUrgent = severity === 'red' || severity === 'critical';
    osc.frequency.setValueAtTime(isUrgent ? 784 : 587, ctx.currentTime);
    if (isUrgent) {
      osc.frequency.setValueAtTime(988, ctx.currentTime + 0.11);
    }
    gain.gain.setValueAtTime(0.06, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.25);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.26);
  } catch {
    // ignore audio policy errors
  }
}
