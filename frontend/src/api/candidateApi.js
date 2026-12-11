import { apiRequest } from './client';

export const candidateApi = {
  upload: (token, files) => {
    const formData = new FormData();
    for (const file of files) formData.append('files', file);
    return apiRequest('/candidates/upload', { method: 'POST', token, multipart: formData });
  },

  stats: (token) => apiRequest('/candidates/stats', { token }),

  search: (token, filters) => {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(filters)) {
      if (value !== '' && value !== null && value !== undefined) params.set(key, String(value));
    }
    return apiRequest(`/candidates/search?${params.toString()}`, { token });
  },

  list: (token, { status = '', limit = 50 } = {}) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (status) params.set('status', status);
    return apiRequest(`/candidates?${params.toString()}`, { token });
  },

  retryFailed: (token) => apiRequest('/candidates/retry-failed', { method: 'POST', token }),

  remove: (token, code) =>
    apiRequest(`/candidates/${encodeURIComponent(code)}`, { method: 'DELETE', token }),
};
