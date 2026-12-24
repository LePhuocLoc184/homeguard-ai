/**
 * Unified server timestamp parser & Asia/Ho_Chi_Minh (+07:00) formatter.
 * Ensures bare UTC ISO strings (missing 'Z' or '+00:00') are always parsed as UTC, never local time.
 */

export const VN_TIMEZONE = 'Asia/Ho_Chi_Minh';

export function parseServerDate(value) {
  if (!value) return null;
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value;

  let s = String(value).trim();
  if (!s) return null;

  // Normalize SQLite space separator "YYYY-MM-DD HH:MM:SS" -> "YYYY-MM-DDTHH:MM:SS"
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(s)) {
    s = s.replace(' ', 'T');
  }

  // Append 'Z' if timestamp carries no timezone offset (e.g. neither trailing Z nor +-HH:MM)
  const hasOffset = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(s);
  if (!hasOffset && /^\d{4}-\d{2}-\d{2}T/.test(s)) {
    s = `${s}Z`;
  }

  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function getVNDateKey(value) {
  const d = parseServerDate(value);
  if (!d) return '';
  return d.toLocaleDateString('en-CA', { timeZone: VN_TIMEZONE });
}

export function formatTimeVN(value) {
  const d = parseServerDate(value);
  if (!d) return '—';
  return d.toLocaleTimeString('vi-VN', {
    timeZone: VN_TIMEZONE,
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function formatDateTimeVN(value) {
  const d = parseServerDate(value);
  if (!d) return '—';
  return d.toLocaleString('vi-VN', {
    timeZone: VN_TIMEZONE,
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  });
}

export function getDateGroupLabelVN(value, nowInput = new Date()) {
  const d = parseServerDate(value);
  if (!d) return 'Không rõ ngày';

  const dKey = getVNDateKey(d);
  const now = nowInput instanceof Date ? nowInput : parseServerDate(nowInput) || new Date();
  const todayKey = getVNDateKey(now);
  const yesterdayKey = getVNDateKey(new Date(now.getTime() - 24 * 60 * 60 * 1000));

  if (dKey === todayKey) return 'Hôm nay';
  if (dKey === yesterdayKey) return 'Hôm qua';
  return d.toLocaleDateString('vi-VN', {
    timeZone: VN_TIMEZONE,
    weekday: 'long',
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  });
}

export function remainingMinutesFromUtc(value, nowMs = Date.now()) {
  const d = parseServerDate(value);
  if (!d) return 0;
  const diff = d.getTime() - nowMs;
  return diff > 0 ? Math.max(1, Math.ceil(diff / 60000)) : 0;
}
