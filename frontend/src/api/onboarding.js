import api from './axios'

export const onboardingAPI = {
  config: () => api.get('/api/onboarding/config'),
  state: () => api.get('/api/onboarding/state'),
  updateState: (payload) => api.put('/api/onboarding/state', payload),
  profile: () => api.get('/api/onboarding/profile'),
  saveProfile: (payload) => api.put('/api/onboarding/profile', payload),
  analyzeWebsite: (url, force = false) => api.post('/api/onboarding/website-analysis', { url, force }),
  suggestIcp: (description) => api.post('/api/onboarding/icp/suggest', { description }),
  progress: () => api.get('/api/onboarding/progress'),
  updateProgress: (payload) => api.post('/api/onboarding/progress', payload),
  dismissGuidance: (tipId) => api.post('/api/onboarding/guidance/dismiss', { tip_id: tipId }),
  resetGuidance: () => api.post('/api/onboarding/guidance/reset'),
  feedback: (payload) => api.post('/api/onboarding/feedback', payload),
  demo: () => api.get('/api/onboarding/demo'),
  demoAction: (action) => api.post('/api/onboarding/demo/action', { action }),
  createGuided: (payload, idempotencyKey) => api.post('/api/onboarding/guided-campaigns', payload, {
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {},
  }),
  guided: (id) => api.get(`/api/onboarding/guided-campaigns/${id}`),
  updateGuided: (id, payload) => api.patch(`/api/onboarding/guided-campaigns/${id}`, payload),
  launchGuided: (id, payload) => api.post(`/api/onboarding/guided-campaigns/${id}/launch`, payload),
  whyLead: (leadId) => api.get(`/api/onboarding/leads/${leadId}/why`),
  researchLead: (leadId) => api.post(`/api/onboarding/leads/${leadId}/research`),
}

export function errorText(error, fallback) {
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail
  if (detail && typeof detail.message === 'string') return detail.message
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0]
    if (typeof first === 'string') return first
    if (first?.msg) return String(first.msg)
  }
  return fallback
}

export async function pathAfterAuth() {
  try {
    const { data } = await onboardingAPI.state()
    if (data?.enabled && data?.show_welcome) return '/getting-started'
  } catch {
    // A missing onboarding service should not block the existing workspace.
  }
  return '/dashboard'
}
