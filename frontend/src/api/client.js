const API_BASE = '';

let onUnauthorizedHandler = null;
let onSudoRequiredHandler = null;
let cachedCsrfToken = '';

export function setUnauthorizedHandler(fn) {
  onUnauthorizedHandler = fn;
}

export function setSudoRequiredHandler(fn) {
  onSudoRequiredHandler = fn;
}

export function setCsrfToken(token) {
  if (token) cachedCsrfToken = token;
}

export function getCsrfToken() {
  if (typeof document !== 'undefined') {
    const match = document.cookie.match(/(?:^|;\s*)hg_csrf=([^;]+)/);
    if (match) return decodeURIComponent(match[1]);
  }
  return cachedCsrfToken;
}

async function request(path, options = {}, isRetry = false) {
  const method = (options.method || 'GET').toUpperCase();
  const headers = { ...(options.headers || {}) };
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) headers['X-CSRF-Token'] = csrf;
  }

  const response = await fetch(`${API_BASE}${path}`, {
    credentials: 'same-origin',
    ...options,
    headers,
  });

  if (response.status === 401 && !path.startsWith('/api/auth/')) {
    if (onUnauthorizedHandler) onUnauthorizedHandler();
  }

  if (response.status === 428 && !isRetry && onSudoRequiredHandler) {
    const unlocked = await onSudoRequiredHandler();
    if (unlocked) {
      return request(path, options, true);
    }
  }

  if (response.status === 204) {
    return null;
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || `Request failed (${response.status})`);
  }
  return data;
}

/**
 * Download a protected file (e.g. Sudo-gated backup) via fetch so HTTP 428
 * triggers the Sudo Re-Auth prompt instead of rendering raw JSON.
 */
export async function downloadProtectedFile(path, fallbackName = 'download.bin', options = {}, isRetry = false) {
  const method = (options.method || 'GET').toUpperCase();
  const headers = { ...(options.headers || {}) };
  if (method !== 'GET') {
    const csrf = getCsrfToken();
    if (csrf) headers['X-CSRF-Token'] = csrf;
  }
  const response = await fetch(`${API_BASE}${path}`, {
    credentials: 'same-origin',
    ...options,
    method,
    headers,
  });
  if (response.status === 428 && !isRetry && onSudoRequiredHandler) {
    const unlocked = await onSudoRequiredHandler();
    if (unlocked) return downloadProtectedFile(path, fallbackName, options, true);
    throw new Error('Cần xác thực lại (Sudo) để tải file.');
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || `Download failed (${response.status})`);
  }
  const disposition = response.headers.get('Content-Disposition') || '';
  const match = disposition.match(/filename="?([^";]+)"?/i);
  const filename = match ? match[1] : fallbackName;
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  return filename;
}

export const api = {
  // Auth, 2FA, Sessions & Sudo
  getAuthStatus: async () => {
    const res = await request('/api/auth/status');
    if (res?.csrf_token) setCsrfToken(res.csrf_token);
    return res;
  },
  setupAdmin: (payload) =>
    request('/api/auth/setup', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  login: async (payload) => {
    const res = await request('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (res?.csrf_token) setCsrfToken(res.csrf_token);
    return res;
  },
  logout: () => request('/api/auth/logout', { method: 'POST' }),
  reauth: (payload) =>
    request('/api/auth/reauth', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  setup2fa: () => request('/api/auth/2fa/setup', { method: 'POST' }),
  enable2fa: (code) =>
    request('/api/auth/2fa/enable', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code }),
    }),
  disable2fa: () => request('/api/auth/2fa/disable', { method: 'POST' }),
  listSessions: () => request('/api/auth/sessions'),
  revokeSession: (id) => request(`/api/auth/sessions/${id}`, { method: 'DELETE' }),
  revokeOtherSessions: () => request('/api/auth/sessions/revoke-others', { method: 'POST' }),
  changePassword: async (payload) => {
    const res = await request('/api/auth/change-password', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (res?.csrf_token) setCsrfToken(res.csrf_token);
    return res;
  },

  // System
  getStatus: () => request('/api/system/status'),
  setHouseMode: (
    houseMode,
    { delaySeconds = 0, revertAfterMinutes = 0, revertToMode = null } = {}
  ) =>
    request('/api/system/mode', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        house_mode: houseMode,
        updated_by: 'dashboard',
        delay_seconds: delaySeconds,
        revert_after_minutes: revertAfterMinutes,
        revert_to_mode: revertToMode,
      }),
    }),
  cancelPendingMode: () =>
    request('/api/system/mode/cancel-pending', { method: 'POST' }),
  updateModeProfiles: (profiles) =>
    request('/api/system/mode-profiles', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profiles }),
    }),
  resetModeProfiles: () =>
    request('/api/system/mode-profiles/reset', { method: 'POST' }),
  triggerPanic: (note = '') =>
    request('/api/system/panic', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ note }),
    }),
  clearPanic: () => request('/api/system/panic/clear', { method: 'POST' }),
  listPresence: () => request('/api/system/presence'),
  setSystemMaintenance: (minutes = 60, note = '') =>
    request('/api/system/maintenance', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ minutes, note }),
    }),
  updateSettings: (payload) =>
    request('/api/system/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  // Cameras & Zone Studio
  listCameras: () => request('/api/cameras'),
  createCamera: (payload) =>
    request('/api/cameras', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateCamera: (cameraId, payload) =>
    request(`/api/cameras/${encodeURIComponent(cameraId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  rotateCameraCredentials: (
    cameraId,
    rotateFtp = true,
    rotateToken = true,
    friendlyFtp = true
  ) =>
    request(
      `/api/cameras/${encodeURIComponent(cameraId)}/rotate-credentials?rotate_ftp=${rotateFtp}&rotate_token=${rotateToken}&friendly_ftp=${friendlyFtp}`,
      { method: 'POST' }
    ),
  updateCameraRoi: (cameraId, polygons) =>
    request(`/api/cameras/${encodeURIComponent(cameraId)}/roi`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ polygons }),
    }),
  addIgnoreZone: (cameraId, zone) =>
    request(`/api/cameras/${encodeURIComponent(cameraId)}/add-ignore-zone`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(zone),
    }),
  snoozeCamera: (cameraId, minutes = 15) =>
    request(`/api/cameras/${encodeURIComponent(cameraId)}/snooze?minutes=${minutes}`, {
      method: 'POST',
    }),
  setCameraMaintenance: (cameraId, minutes = 60, note = '') =>
    request(`/api/cameras/${encodeURIComponent(cameraId)}/maintenance`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ minutes, note }),
    }),
  setCameraReference: (cameraId) =>
    request(`/api/cameras/${encodeURIComponent(cameraId)}/set-reference`, {
      method: 'POST',
    }),
  getCameraDiagnostics: (cameraId) =>
    request(`/api/cameras/${encodeURIComponent(cameraId)}/diagnostics`),
  getCameraHeatmap: (cameraId, days = 7) =>
    request(`/api/cameras/${encodeURIComponent(cameraId)}/heatmap?days=${days}`),
  getSuggestedIgnoreZones: (cameraId, days = 14) =>
    request(`/api/cameras/${encodeURIComponent(cameraId)}/suggested-ignore-zones?days=${days}`),
  deleteCamera: (cameraId) =>
    request(`/api/cameras/${encodeURIComponent(cameraId)}`, { method: 'DELETE' }),

  // Events, Search, Cursor, Trash & Active Learning
  listEvents: ({
    cameraId,
    alertLevel,
    date,
    startDate,
    endDate,
    q,
    hour,
    hourStart,
    hourEnd,
    unacknowledgedOnly,
    starredOnly,
    falsePositiveOnly,
    fallOnly,
    onlyDeleted,
    includeDeleted,
    cursor,
    limit = 48,
    offset = 0,
    signal,
  } = {}) => {
    const params = new URLSearchParams();
    if (cameraId) params.set('camera_id', cameraId);
    if (alertLevel) params.set('alert_level', alertLevel);
    if (date) params.set('date', date);
    if (startDate) params.set('start_date', startDate);
    if (endDate) params.set('end_date', endDate);
    if (q && q.trim()) params.set('q', q.trim());
    if (hour !== undefined && hour !== null && hour !== '') params.set('hour', String(hour));
    if (hourStart !== undefined && hourStart !== null && hourStart !== '') params.set('hour_start', String(hourStart));
    if (hourEnd !== undefined && hourEnd !== null && hourEnd !== '') params.set('hour_end', String(hourEnd));
    if (unacknowledgedOnly) params.set('unacknowledged_only', 'true');
    if (starredOnly) params.set('starred_only', 'true');
    if (falsePositiveOnly) params.set('false_positive_only', 'true');
    if (fallOnly) params.set('fall_only', 'true');
    if (onlyDeleted) params.set('only_deleted', 'true');
    if (includeDeleted) params.set('include_deleted', 'true');
    if (cursor) params.set('cursor', cursor);
    params.set('limit', String(limit));
    params.set('offset', String(offset));
    return request(`/api/events?${params.toString()}`, signal ? { signal } : {});
  },
  getEventSummary: (cameraId = '') =>
    request(`/api/events/summary${cameraId ? `?camera_id=${encodeURIComponent(cameraId)}` : ''}`),
  ackEvent: (eventId) => request(`/api/events/${eventId}/ack`, { method: 'POST' }),
  analyzeEventAi: (eventId) => request(`/api/events/${eventId}/analyze-ai`, { method: 'POST' }),
  restoreEvent: (eventId) => request(`/api/events/${eventId}/restore`, { method: 'POST' }),
  permanentDeleteEvent: (eventId) => request(`/api/events/${eventId}/permanent`, { method: 'DELETE' }),
  enrollFaceFromEvent: (eventId, payload) =>
    request(`/api/events/${eventId}/enroll-face`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  bulkEvents: (eventIds, action) =>
    request('/api/events/bulk', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ event_ids: eventIds, action }),
    }),
  exportEventsCsvUrl: ({ cameraId, alertLevel, startDate, endDate } = {}) => {
    const params = new URLSearchParams();
    if (cameraId) params.set('camera_id', cameraId);
    if (alertLevel) params.set('alert_level', alertLevel);
    if (startDate) params.set('start_date', startDate);
    if (endDate) params.set('end_date', endDate);
    return `/api/events/export.csv?${params.toString()}`;
  },
  eventEvidenceZipUrl: (eventId) => `/api/events/${eventId}/evidence.zip`,
  listIncidents: (limit = 20) => request(`/api/events/incidents?limit=${limit}`),
  acknowledgeIncident: (incidentId) =>
    request(`/api/events/incidents/${encodeURIComponent(incidentId)}/ack`, {
      method: 'POST',
    }),

  ingestSnapshot: (cameraId, file, source = 'simulator', forceAnalyze = false) => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('source', source);
    formData.append('force_analyze', forceAnalyze ? 'true' : 'false');
    return request(`/api/ingest/${encodeURIComponent(cameraId)}`, {
      method: 'POST',
      body: formData,
    });
  },

  // Faces & Threshold Lab
  listFaces: () => request('/api/faces'),
  createFace: (payload) =>
    request('/api/faces', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateFace: (faceId, payload) =>
    request(`/api/faces/${faceId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteFace: (faceId) => request(`/api/faces/${faceId}`, { method: 'DELETE' }),
  uploadFaceSamples: (faceId, files) => {
    const formData = new FormData();
    for (const f of files) formData.append('files', f);
    return request(`/api/faces/${faceId}/samples`, { method: 'POST', body: formData });
  },
  deleteFaceSample: (faceId, sampleId) =>
    request(`/api/faces/${faceId}/samples/${sampleId}`, { method: 'DELETE' }),
  compareTwoFaces: (fileA, fileB, threshold) => {
    const formData = new FormData();
    formData.append('file_a', fileA);
    formData.append('file_b', fileB);
    formData.append('threshold', String(threshold));
    return request('/api/faces/compare', { method: 'POST', body: formData });
  },

  // Schedules
  listSchedules: () => request('/api/schedules'),
  createSchedule: (payload) =>
    request('/api/schedules', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateSchedule: (scheduleId, payload) =>
    request(`/api/schedules/${scheduleId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteSchedule: (scheduleId) =>
    request(`/api/schedules/${scheduleId}`, { method: 'DELETE' }),

  // Assistant
  askAssistant: (question, cameraId = null, sessionId = null, uiProfile = 'admin') =>
    request('/api/assistant/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        question,
        camera_id: cameraId || null,
        session_id: sessionId || null,
        ui_profile: uiProfile || 'admin',
      }),
    }),
  clearAssistantHistory: (sessionId = null) => {
    const qs = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : '';
    return request(`/api/assistant/clear${qs}`, { method: 'POST' });
  },

  // Analytics & Admin
  getAnalytics: (days = 7) => request(`/api/analytics/summary?days=${days}`),
  getSystemHealth: () => request('/api/admin/system-health'),
  getStorageSummary: () => request('/api/admin/storage-summary'),
  purgeEvents: (payload) =>
    request('/api/events/purge', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  triggerCleanup: (retentionDays = null) =>
    request(
      retentionDays !== null
        ? `/api/admin/cleanup?retention_days=${retentionDays}`
        : '/api/admin/cleanup',
      { method: 'POST' }
    ),
  cleanupOrphans: (dryRun = true, minAgeHours = 24) =>
    request(
      `/api/admin/cleanup-orphans?dry_run=${dryRun}&min_age_hours=${minAgeHours}`,
      { method: 'POST' }
    ),
  backupUrl: (includeSnapshots = false, passphrase = '') => {
    const params = new URLSearchParams({ include_snapshots: String(includeSnapshots) });
    if (passphrase) params.set('passphrase', passphrase);
    return `/api/admin/backup?${params.toString()}`;
  },
  downloadBackup: (includeSnapshots = false, passphrase = '') => {
    const formData = new FormData();
    formData.append('include_snapshots', String(includeSnapshots));
    formData.append('passphrase', passphrase || '');
    return downloadProtectedFile(
      '/api/admin/backup',
      passphrase ? 'homeguard_backup.hgbackup' : 'homeguard_backup.zip',
      { method: 'POST', body: formData }
    );
  },
  verifyBackup: (file, passphrase = '') => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('passphrase', passphrase);
    return request('/api/admin/backup/verify', { method: 'POST', body: formData });
  },
  restoreBackup: (file, passphrase = '') => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('passphrase', passphrase);
    return request('/api/admin/backup/restore', { method: 'POST', body: formData });
  },
  listAuditLogs: ({ action, limit = 50, offset = 0 } = {}) => {
    const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (action) params.set('action', action);
    return request(`/api/admin/audit-logs?${params.toString()}`);
  },
  verifyAuditChain: () => request('/api/admin/audit-logs/verify'),
  listUsers: () => request('/api/admin/users'),
  createUser: (payload) =>
    request('/api/admin/users', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateUser: (userId, payload) =>
    request(`/api/admin/users/${userId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  listApiTokens: () => request('/api/admin/api-tokens'),
  createApiToken: (payload) =>
    request('/api/admin/api-tokens', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  revokeApiToken: (id) => request(`/api/admin/api-tokens/${id}`, { method: 'DELETE' }),
  testEscalation: () => request('/api/admin/test-escalation', { method: 'POST' }),

  // Unified Notifications & Web Push (VAPID)
  listNotifications: ({ tab = 'all', limit = 40, cursor = null } = {}) => {
    const params = new URLSearchParams({ tab, limit: String(limit) });
    if (cursor) params.set('cursor', cursor);
    return request(`/api/notifications?${params.toString()}`);
  },
  markNotificationRead: (id) =>
    request(`/api/notifications/${id}/read`, { method: 'POST' }),
  markAllNotificationsRead: () =>
    request('/api/notifications/read-all', { method: 'POST' }),
  deleteNotification: (id) =>
    request(`/api/notifications/${id}`, { method: 'DELETE' }),
  clearNotifications: (payload) =>
    request('/api/notifications/clear', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  actOnNotification: (id, action) =>
    request(`/api/notifications/${id}/action`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    }),
  getPushPublicKey: () => request('/api/notifications/push/public-key'),
  listPushDevices: () => request('/api/notifications/push/devices'),
  subscribePushDevice: (payload) =>
    request('/api/notifications/push/subscribe', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updatePushDevice: (id, payload) =>
    request(`/api/notifications/push/devices/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deletePushDevice: (id) =>
    request(`/api/notifications/push/devices/${id}`, { method: 'DELETE' }),
  testWebPush: (deviceId = null) =>
    request('/api/notifications/push/test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ device_id: deviceId }),
    }),
};
