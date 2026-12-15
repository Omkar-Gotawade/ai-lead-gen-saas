import api from './axios'

// Authentication API
export const authAPI = {
  register: (email, password, full_name) =>
    api.post('/auth/register', { email, password, ...(full_name && { full_name }) }),
  
  login: (email, password) =>
    api.post('/auth/login', { email, password }),

  verifyEmail: (payload) =>
    api.post('/auth/verify-email', payload),

  resendVerification: (email) =>
    api.post('/auth/resend-verification', { email }),

  getRegistrationConfig: () =>
    api.get('/auth/registration-config'),

  acceptInvite: (token, password, password_confirm) =>
    api.post('/auth/accept-invite', { token, password, password_confirm }),
}

// Early Access API (public)
export const earlyAccessAPI = {
  apply: (payload) =>
    api.post('/api/early-access/apply', payload),

  getStatus: (token) =>
    api.get('/api/early-access/status', { params: { token } }),
}

// User Usage API (real DB-backed quota & usage visibility)
export const usageAPI = {
  getMyUsage: () => api.get('/api/usage/me'),
}

// Admin API (requires admin role)
export const adminAPI = {
  listEarlyAccess: (params = {}) =>
    api.get('/api/admin/early-access', { params }),

  getEarlyAccess: (applicationId) =>
    api.get(`/api/admin/early-access/${applicationId}`),

  approveEarlyAccess: (applicationId) =>
    api.post(`/api/admin/early-access/${applicationId}/approve`),

  rejectEarlyAccess: (applicationId, rejection_reason) =>
    api.post(`/api/admin/early-access/${applicationId}/reject`, {
      ...(rejection_reason ? { rejection_reason } : {}),
    }),

  resendEarlyAccessInvite: (applicationId) =>
    api.post(`/api/admin/early-access/${applicationId}/resend-invite`),

  listAccounts: (params = {}) =>
    api.get('/api/admin/accounts', { params }),

  getAccountDetail: (userId) =>
    api.get(`/api/admin/accounts/${userId}`),

  getAccountUsage: (userId) =>
    api.get(`/api/admin/accounts/${userId}/usage`),

  updateAccountQuotas: (userId, payload) =>
    api.patch(`/api/admin/accounts/${userId}/quotas`, payload),

  updateAccountStatus: (userId, payload) =>
    api.patch(`/api/admin/accounts/${userId}/status`, payload),
}

// Leads API
export const leadsAPI = {
  getLeads: (page = 1, pageSize = 50, search = '') =>
    api.get('/leads', { params: { page, page_size: pageSize, ...(search && { search }) } }),
  
  getLead: (id) =>
    api.get(`/leads/${id}`),
  
  createLead: (data) =>
    api.post('/leads', data),
  
  updateLead: (id, data) =>
    api.put(`/leads/${id}`, data),
  
  deleteLead: (id) =>
    api.delete(`/leads/${id}`),
  
  uploadCSV: (file) => {
    const formData = new FormData()
    formData.append('file', file)
    return api.post('/leads/upload_csv', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    })
  },
  
  enrichLead: (id) =>
    api.post(`/leads/${id}/enrich`),
}

export default api
