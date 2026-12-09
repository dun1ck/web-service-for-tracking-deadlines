const API_BASE = '/api/v1';

const ACCESS_KEY = 'sp_access_token';
const REFRESH_KEY = 'sp_refresh_token';

export function getAccessToken() {
  return localStorage.getItem(ACCESS_KEY);
}

export function getRefreshToken() {
  return localStorage.getItem(REFRESH_KEY);
}

export function saveTokens(accessToken, refreshToken) {
  if (accessToken) localStorage.setItem(ACCESS_KEY, accessToken);
  if (refreshToken) localStorage.setItem(REFRESH_KEY, refreshToken);
}

export function clearTokens() {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

async function refreshAccessToken() {
  const refresh = getRefreshToken();
  if (!refresh) return null;
  const resp = await fetch(`${API_BASE}/auth/refresh`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ refresh_token: refresh }),
  });
  if (!resp.ok) {
    clearTokens();
    return null;
  }
  const data = await resp.json();
  saveTokens(data.access_token, data.refresh_token);
  return data.access_token;
}

export async function apiRequest(path, options = {}) {
  const { method = 'GET', body, auth = true, retry = true } = options;
  const headers = { 'Content-Type': 'application/json' };
  if (auth) {
    const token = getAccessToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (resp.status === 401 && auth && retry && getRefreshToken()) {
    const newToken = await refreshAccessToken();
    if (newToken) {
      return apiRequest(path, { ...options, retry: false });
    }
  }

  const text = await resp.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }

  if (!resp.ok) {
    const detail = data?.detail;
    let message = 'Ошибка при обращении к серверу';
    if (typeof detail === 'string') {
      message = detail;
    } else if (Array.isArray(detail) && detail.length > 0) {
      message = detail
        .map((item) => (item?.msg || String(item)).replace(/^Value error,\s*/i, ''))
        .join('; ');
    } else if (detail?.message) {
      message = detail.message;
    }
    const err = new Error(message);
    err.status = resp.status;
    err.detail = detail;
    throw err;
  }

  return data;
}

export const api = {
  // Auth
  login: (payload) => apiRequest('/auth/login', { method: 'POST', body: payload, auth: false }),
  getCaptcha: () => apiRequest('/auth/captcha', { auth: false }),
  registerStarosta: (payload) =>
    apiRequest('/auth/register/starosta', { method: 'POST', body: payload, auth: false }),
  registerStudent: (payload) =>
    apiRequest('/auth/register', { method: 'POST', body: payload, auth: false }),
  getMe: () => apiRequest('/auth/me'),
  logout: () => apiRequest('/auth/logout', { method: 'POST', body: { refresh_token: getRefreshToken() } }),

  // Group
  getMyGroup: () => apiRequest('/groups/me'),
  getGroupMembers: (statusFilter) =>
    apiRequest(`/groups/me/members${statusFilter ? `?status=${statusFilter}` : ''}`),
  approveMember: (memberId, payload) =>
    apiRequest(`/groups/me/members/${memberId}/approve`, { method: 'POST', body: payload }),

  // Dashboard
  getDashboard: () => apiRequest('/dashboard'),

  // Subjects
  getSubjects: () => apiRequest('/subjects'),
  createSubject: (payload) => apiRequest('/subjects', { method: 'POST', body: payload }),

  // Tasks & Verification
  getTasks: (subjectId) =>
    apiRequest(`/tasks${subjectId ? `?subject_id=${subjectId}` : ''}`),
  getTaskDetail: (taskId) => apiRequest(`/tasks/${taskId}`),
  createTask: (payload) => apiRequest('/tasks', { method: 'POST', body: payload }),
  updateMyStatus: (taskId, statusVal) =>
    apiRequest(`/tasks/${taskId}/my-status`, { method: 'PATCH', body: { status: statusVal } }),
  submitTask: (taskId, submissionUrl) =>
    apiRequest(`/tasks/${taskId}/submit`, { method: 'POST', body: { submission_url: submissionUrl } }),
  verifyStudentTask: (taskId, studentId, payload) =>
    apiRequest(`/tasks/${taskId}/students/${studentId}/verify`, { method: 'POST', body: payload }),
  getPendingVerifications: () => apiRequest('/tasks/pending-verification'),

  // Announcements
  getAnnouncements: (isArchived = false) =>
    apiRequest(`/announcements?is_archived=${isArchived}`),
  createAnnouncement: (payload) => apiRequest('/announcements', { method: 'POST', body: payload }),
  updateAnnouncement: (id, payload) =>
    apiRequest(`/announcements/${id}`, { method: 'PATCH', body: payload }),
  markAnnouncementRead: (id) => apiRequest(`/announcements/${id}/read`, { method: 'POST' }),
  deleteAnnouncement: (id) => apiRequest(`/announcements/${id}`, { method: 'DELETE' }),

  // Notifications
  getNotifications: (limit = 20) => apiRequest(`/notifications?limit=${limit}`),
  markNotificationRead: (id) => apiRequest(`/notifications/${id}/read`, { method: 'POST' }),
  markAllNotificationsRead: () => apiRequest('/notifications/read-all', { method: 'POST' }),

  // Files & Antivirus Storage
  getFiles: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return apiRequest(`/files${suffix}`);
  },
  uploadFile: async ({ file, subjectId, taskId, asSubmission = false }) => {
    const form = new FormData();
    form.append('file', file);
    if (subjectId) form.append('subject_id', subjectId);
    if (taskId) form.append('task_id', taskId);
    form.append('as_submission', String(asSubmission));

    const headers = {};
    const token = getAccessToken();
    if (token) headers.Authorization = `Bearer ${token}`;

    const resp = await fetch(`${API_BASE}/files/upload`, {
      method: 'POST',
      headers,
      body: form,
    });
    const data = await resp.json().catch(() => null);
    if (!resp.ok) {
      const detail = data?.detail;
      const message = typeof detail === 'string' ? detail : detail?.message || 'Ошибка загрузки файла';
      throw new Error(message);
    }
    return data;
  },
  downloadFile: async (fileId, filename) => {
    const headers = {};
    const token = getAccessToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    const resp = await fetch(`${API_BASE}/files/${fileId}/download`, { headers });
    if (!resp.ok) throw new Error('Не удалось скачать файл');
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
  deleteFile: (fileId) => apiRequest(`/files/${fileId}`, { method: 'DELETE' }),

  // Task Error Reports (п. 4.2.7 ТЗ)
  createTaskErrorReport: (taskId, message) =>
    apiRequest(`/tasks/${taskId}/error-reports`, { method: 'POST', body: { message } }),
  getTaskErrorReports: (statusFilter) =>
    apiRequest(`/tasks/error-reports${statusFilter ? `?status=${statusFilter}` : ''}`),
  resolveTaskErrorReport: (reportId, resolutionComment) =>
    apiRequest(`/tasks/error-reports/${reportId}/resolve`, {
      method: 'POST',
      body: { resolution_comment: resolutionComment || null },
    }),

  // Calendar N(d) & .ics export
  getCalendar: (startDate, endDate) => {
    const qs = new URLSearchParams();
    if (startDate) qs.set('start_date', startDate);
    if (endDate) qs.set('end_date', endDate);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return apiRequest(`/calendar${suffix}`);
  },
  downloadIcs: async () => {
    const headers = {};
    const token = getAccessToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    const resp = await fetch(`${API_BASE}/calendar/export.ics`, { headers });
    if (!resp.ok) throw new Error('Не удалось экспортировать календарь .ics');
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'study_pulse_deadlines.ics';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  // Analytics Matrix & XLSX/CSV export
  getGroupMatrix: (subjectId) =>
    apiRequest(`/analytics/matrix${subjectId ? `?subject_id=${subjectId}` : ''}`),
  downloadMatrixExport: async (format, subjectId) => {
    const headers = {};
    const token = getAccessToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    const qs = subjectId ? `?subject_id=${subjectId}` : '';
    const resp = await fetch(`${API_BASE}/analytics/export.${format}${qs}`, { headers });
    if (!resp.ok) throw new Error(`Не удалось выгрузить ведомость (${format.toUpperCase()})`);
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `study_pulse_matrix.${format}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};
