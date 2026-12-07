import { apiRequest } from './client';

export const authApi = {
  getHealth: () => apiRequest('/health'),

  bootstrapAdmin: (payload) =>
    apiRequest('/auth/bootstrap-admin', {
      method: 'POST',
      json: payload,
    }),

  requestAccess: (payload) =>
    apiRequest('/auth/request-access', {
      method: 'POST',
      json: payload,
    }),

  login: (username, password) =>
    apiRequest('/auth/login', {
      method: 'POST',
      form: { username, password },
    }),

  getMe: (token) =>
    apiRequest('/auth/me', {
      token,
    }),

  updateProfile: (token, payload) =>
    apiRequest('/auth/profile', {
      method: 'PATCH',
      token,
      json: payload,
    }),

  getPendingUsers: (token) =>
    apiRequest('/auth/pending-users', {
      token,
    }),

  verifyUser: (token, userId, payload) =>
    apiRequest(`/auth/verify-user/${userId}`, {
      method: 'POST',
      token,
      json: payload,
    }),

  createUserByAdmin: (token, payload) =>
    apiRequest('/auth/users', {
      method: 'POST',
      token,
      json: payload,
    }),
};
