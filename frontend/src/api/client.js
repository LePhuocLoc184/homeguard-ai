const API_BASE = '';

let onUnauthorizedHandler = null;
export function setUnauthorizedHandler(fn) {
  onUnauthorizedHandler = fn;
}

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    credentials: 'same-origin',
    ...options,
  });
  if (response.status === 401 && !path.startsWith('/api/auth/')) {
    if (onUnauthorizedHandler) onUnauthorizedHandler();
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

export const api = {
  // Auth
  getAuthStatus: () => request('/api/auth/status'),
  setupAdmin: (payload) =>
    request('/api/auth/setup', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  login: (payload) =>
    request('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  logout: () => request('/api/auth/logout', { method: 'POST' }),
  changePassword: (payload) =>
    request('/api/auth/change-password', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  // System
  getStatus: () => request('/api/system/status'),
  setHouseMode: (houseMode) =>
    request('/api/system/mode', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ house_mode: houseMode, updated_by: 'dashboard' }),
    }),
  updateSettings: (payload) =>
    request('/api/system/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  // Cameras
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
  rotateCameraCredentials: (cameraId, rotateFtp = true, rotateToken = true) =>
    request(
      `/api/cameras/${encodeURIComponent(cameraId)}/rotate-credentials?rotate_ftp=${rotateFtp}&rotate_token=${rotateToken}`,
      { method: 'POST' }
    ),
  updateCameraRoi: (cameraId, polygons) =>
    request(`/api/cameras/${encodeURIComponent(cameraId)}/roi`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ polygons }),
    }),
  snoozeCamera: (cameraId, minutes = 15) =>
    request(`/api/cameras/${encodeURIComponent(cameraId)}/snooze?minutes=${minutes}`, {
      method: 'POST',
    }),
  deleteCamera: (cameraId) =>
    request(`/api/cameras/${encodeURIComponent(cameraId)}`, {
      method: 'DELETE',
    }),

  // Events
  listEvents: ({
    cameraId,
    alertLevel,
    date,
    startDate,
    endDate,
    unacknowledgedOnly,
    starredOnly,
    falsePositiveOnly,
    fallOnly,
    limit = 48,
    offset = 0,
  } = {}) => {
    const params = new URLSearchParams();
    if (cameraId) params.set('camera_id', cameraId);
    if (alertLevel) params.set('alert_level', alertLevel);
    if (date) params.set('date', date);
    if (startDate) params.set('start_date', startDate);
    if (endDate) params.set('end_date', endDate);
    if (unacknowledgedOnly) params.set('unacknowledged_only', 'true');
    if (starredOnly) params.set('starred_only', 'true');
    if (falsePositiveOnly) params.set('false_positive_only', 'true');
    if (fallOnly) params.set('fall_only', 'true');
    params.set('limit', String(limit));
    params.set('offset', String(offset));
    return request(`/api/events?${params.toString()}`);
  },
  ackEvent: (eventId) => request(`/api/events/${eventId}/ack`, { method: 'POST' }),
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

  ingestSnapshot: (cameraId, file, source = 'simulator') => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('source', source);
    return request(`/api/ingest/${encodeURIComponent(cameraId)}`, {
      method: 'POST',
      body: formData,
    });
  },

  // Faces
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
  askAssistant: (question, cameraId = null) =>
    request('/api/assistant/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, camera_id: cameraId || null }),
    }),

  // Analytics & Admin
  getAnalytics: (days = 7) => request(`/api/analytics/summary?days=${days}`),
  getSystemHealth: () => request('/api/admin/system-health'),
  triggerCleanup: (retentionDays = null) =>
    request(
      retentionDays !== null
        ? `/api/admin/cleanup?retention_days=${retentionDays}`
        : '/api/admin/cleanup',
      { method: 'POST' }
    ),
  backupUrl: (includeSnapshots = false) =>
    `/api/admin/backup?include_snapshots=${includeSnapshots}`,
  listAuditLogs: ({ action, limit = 50, offset = 0 } = {}) => {
    const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (action) params.set('action', action);
    return request(`/api/admin/audit-logs?${params.toString()}`);
  },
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
};
