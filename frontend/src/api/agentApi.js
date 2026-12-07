import { apiRequest } from './client';

export const agentApi = {
  query: (token, { message, history = [] }) =>
    apiRequest('/query', {
      method: 'POST',
      token,
      json: { message, history },
    }),

  getLeaves: (token, { status = '', limit = 50 } = {}) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (status) {
      params.set('status', status);
    }
    return apiRequest(`/hr/leaves?${params.toString()}`, { token });
  },

  submitLeave: (token, { leave_type, start_date, end_date, reason }) =>
    apiRequest('/hr/leaves', {
      method: 'POST',
      token,
      json: { leave_type, start_date, end_date, reason },
    }),

  decideLeave: (token, requestCode, { decision, comment = '' }) =>
    apiRequest(`/hr/leaves/${encodeURIComponent(requestCode)}/decision`, {
      method: 'PATCH',
      token,
      json: { decision, comment },
    }),
};
