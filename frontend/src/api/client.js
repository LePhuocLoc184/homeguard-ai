const API_BASE = '';

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, options);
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

  listEvents: ({ cameraId, alertLevel, date, limit = 50, offset = 0 } = {}) => {
    const params = new URLSearchParams();
    if (cameraId) params.set('camera_id', cameraId);
    if (alertLevel) params.set('alert_level', alertLevel);
    if (date) params.set('date', date);
    params.set('limit', String(limit));
    params.set('offset', String(offset));
    return request(`/api/events?${params.toString()}`);
  },

  ackEvent: (eventId) =>
    request(`/api/events/${eventId}/ack`, {
      method: 'POST',
    }),

  ingestSnapshot: (cameraId, file, source = 'simulator') => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('source', source);
    return request(`/api/ingest/${encodeURIComponent(cameraId)}`, {
      method: 'POST',
      body: formData,
    });
  },

  // Phase 2: Faces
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

  deleteFace: (faceId) =>
    request(`/api/faces/${faceId}`, {
      method: 'DELETE',
    }),

  uploadFaceSamples: (faceId, files) => {
    const formData = new FormData();
    for (const f of files) {
      formData.append('files', f);
    }
    return request(`/api/faces/${faceId}/samples`, {
      method: 'POST',
      body: formData,
    });
  },

  deleteFaceSample: (faceId, sampleId) =>
    request(`/api/faces/${faceId}/samples/${sampleId}`, {
      method: 'DELETE',
    }),

  // Phase 2: Schedules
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
    request(`/api/schedules/${scheduleId}`, {
      method: 'DELETE',
    }),

  // Phase 3: Quản gia AI
  askAssistant: (question, cameraId = null) =>
    request('/api/assistant/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, camera_id: cameraId || null }),
    }),
};
