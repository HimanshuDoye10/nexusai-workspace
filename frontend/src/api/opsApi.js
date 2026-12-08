import { apiRequest } from './client';

export const opsApi = {
  getTickets: (token, { department = '', status = '', limit = 50 } = {}) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (department) params.set('department', department);
    if (status) params.set('status', status);
    return apiRequest(`/tickets?${params.toString()}`, { token });
  },

  createTicket: (token, payload) =>
    apiRequest('/tickets', {
      method: 'POST',
      token,
      json: payload,
    }),

  updateTicket: (token, ticketCode, payload) =>
    apiRequest(`/tickets/${encodeURIComponent(ticketCode)}`, {
      method: 'PATCH',
      token,
      json: payload,
    }),

  getExpenses: (token, { status = '', department = '', limit = 50 } = {}) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (status) params.set('status', status);
    if (department) params.set('department', department);
    return apiRequest(`/finance/expenses?${params.toString()}`, { token });
  },

  submitExpense: (token, payload) =>
    apiRequest('/finance/expenses', {
      method: 'POST',
      token,
      json: payload,
    }),

  decideExpense: (token, claimCode, { decision, comment = '' }) =>
    apiRequest(`/finance/expenses/${encodeURIComponent(claimCode)}/decision`, {
      method: 'PATCH',
      token,
      json: { decision, comment },
    }),

  getDepartmentBudget: (token, department = '') => {
    const params = new URLSearchParams();
    if (department) params.set('department', department);
    const qs = params.toString();
    return apiRequest(`/finance/budget${qs ? `?${qs}` : ''}`, { token });
  },
};
