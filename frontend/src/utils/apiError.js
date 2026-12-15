/**
 * Extract a human-readable, actionable error message from Axios/FastAPI errors,
 * including structured C3 quota_exceeded payloads.
 */
export function extractApiError(err, fallback = 'An unexpected error occurred.') {
  const detail = err?.response?.data?.detail
  if (!detail) {
    return err?.message || fallback
  }
  if (typeof detail === 'string') {
    return detail
  }
  if (typeof detail === 'object') {
    if (detail.error === 'quota_exceeded') {
      const base = detail.message || 'Quota limit reached.'
      const extra = detail.reset_at ? ` Resets at ${detail.reset_at}.` : ''
      return `${base}${extra}`.trim()
    }
    if (detail.message) {
      return detail.message
    }
  }
  return fallback
}
