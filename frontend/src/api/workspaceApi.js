import { apiRequest } from './client';

export const workspaceApi = {
  ingestText: (token, payload) =>
    apiRequest('/ingest/text', {
      method: 'POST',
      token,
      json: payload,
    }),

  ingestFile: (token, { file, department, access_level, owner_id }) => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('department', department);
    formData.append('access_level', access_level);
    if (owner_id) {
      formData.append('owner_id', owner_id);
    }
    return apiRequest('/ingest/file', {
      method: 'POST',
      token,
      multipart: formData,
    });
  },

  getDocuments: (token, limit = 50) =>
    apiRequest(`/documents?limit=${encodeURIComponent(limit)}`, {
      token,
    }),

  retrieve: (token, { query, top_k = 5 }) =>
    apiRequest('/retrieve', {
      method: 'POST',
      token,
      json: { query, top_k },
    }),

  getNotifications: (token, { unreadOnly = false, limit = 50 } = {}) =>
    apiRequest(
      `/notifications?unread_only=${unreadOnly ? 'true' : 'false'}&limit=${encodeURIComponent(limit)}`,
      { token },
    ),

  markNotificationRead: (token, notificationId) =>
    apiRequest(`/notifications/${encodeURIComponent(notificationId)}/read`, {
      method: 'PATCH',
      token,
    }),

  deleteNotification: (token, notificationId) =>
    apiRequest(`/notifications/${encodeURIComponent(notificationId)}`, {
      method: 'DELETE',
      token,
    }),

  clearReadNotifications: (token) =>
    apiRequest('/notifications/read', { method: 'DELETE', token }),

  getTasks: (token, { status = '', limit = 50 } = {}) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (status) {
      params.set('status', status);
    }
    return apiRequest(`/tasks?${params.toString()}`, { token });
  },

  updateTaskStatus: (token, taskId, payload) =>
    apiRequest(`/tasks/${encodeURIComponent(taskId)}`, {
      method: 'PATCH',
      token,
      json: payload,
    }),
};
