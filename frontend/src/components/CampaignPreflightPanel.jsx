import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, CheckCircle2, RefreshCw, ShieldAlert } from 'lucide-react'
import { getCampaignPreflight } from '../api/campaigns'
import { extractApiError } from '../utils/apiError'
import Button from './ui/Button'

export default function CampaignPreflightPanel({
  campaignId,
  initialPreflight = null,
  onPreflightLoaded,
  onActionPath,
  title = 'Campaign Preflight',
}) {
  const [preflight, setPreflight] = useState(initialPreflight)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (initialPreflight) {
      setPreflight(initialPreflight)
    }
  }, [initialPreflight])

  const loadPreflight = useCallback(async () => {
    if (!campaignId) return
    setLoading(true)
    setError('')
    try {
      const data = await getCampaignPreflight(campaignId)
      setPreflight(data)
      onPreflightLoaded?.(data)
    } catch (err) {
      setError(extractApiError(err, 'Failed to run campaign preflight checks.'))
    } finally {
      setLoading(false)
    }
  }, [campaignId, onPreflightLoaded])

  useEffect(() => {
    loadPreflight()
  }, [loadPreflight])

  const findings = useMemo(() => preflight?.findings || [], [preflight])
  const blockers = useMemo(() => findings.filter((f) => f.severity === 'blocker'), [findings])
  const warnings = useMemo(() => findings.filter((f) => f.severity === 'warning'), [findings])
  const passed = useMemo(() => findings.filter((f) => f.severity === 'pass'), [findings])

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-display font-bold text-ink-900">{title}</h3>
          <p className="text-xs text-ink-500 mt-0.5">
            Live readiness checks for recipients, DNS authentication, sequence content, and daily limits. Does not guarantee inbox placement.
          </p>
          {preflight?.checked_at && (
            <p className="text-[11px] text-ink-400 mt-0.5">
              Last checked: {new Date(preflight.checked_at).toLocaleString()}
            </p>
          )}
        </div>
        <Button type="button" size="sm" variant="secondary" onClick={loadPreflight} loading={loading}>
          <RefreshCw className="w-3.5 h-3.5 mr-1.5" /> Re-run Preflight
        </Button>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700 flex items-center justify-between gap-2">
          <span>{typeof error === 'string' ? error : 'Preflight check failed.'}</span>
          <Button type="button" size="sm" variant="secondary" onClick={loadPreflight}>Retry</Button>
        </div>
      )}

      {loading && !preflight && (
        <div className="rounded-2xl border border-border-subtle bg-surface-1 p-6 text-xs text-ink-500">
          Running campaign readiness checks...
        </div>
      )}

      {preflight && (
        <div className="space-y-4">
          <div className="grid grid-cols-3 gap-3 text-xs">
            <div className="rounded-xl bg-red-50 border border-red-200 p-3">
              <div className="font-bold text-red-700 uppercase">Blockers</div>
              <div className="text-xl font-display font-extrabold text-red-700">{blockers.length}</div>
            </div>
            <div className="rounded-xl bg-amber-50 border border-amber-200 p-3">
              <div className="font-bold text-amber-700 uppercase">Warnings</div>
              <div className="text-xl font-display font-extrabold text-amber-700">{warnings.length}</div>
            </div>
            <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-3">
              <div className="font-bold text-emerald-700 uppercase">Passed</div>
              <div className="text-xl font-display font-extrabold text-emerald-700">{passed.length}</div>
            </div>
          </div>

          {preflight.quotas && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
              <div className="rounded-xl border border-border-subtle bg-surface-1 p-2.5">
                <div className="text-ink-500">Emails Today</div>
                <div className="font-semibold text-ink-900 mt-0.5">
                  {preflight.quotas.emails_sent} / {preflight.quotas.email_limit}
                </div>
              </div>
              <div className="rounded-xl border border-border-subtle bg-surface-1 p-2.5">
                <div className="text-ink-500">Active Campaigns</div>
                <div className="font-semibold text-ink-900 mt-0.5">
                  {preflight.quotas.active_campaigns} / {preflight.quotas.max_active_campaigns}
                </div>
              </div>
              <div className="rounded-xl border border-border-subtle bg-surface-1 p-2.5">
                <div className="text-ink-500">Stored Leads</div>
                <div className="font-semibold text-ink-900 mt-0.5">
                  {preflight.quotas.stored_leads} / {preflight.quotas.max_stored_leads}
                </div>
              </div>
              <div className="rounded-xl border border-border-subtle bg-surface-1 p-2.5">
                <div className="text-ink-500">Max Steps / Campaign</div>
                <div className="font-semibold text-ink-900 mt-0.5">
                  {preflight.quotas.max_sequence_steps}
                </div>
              </div>
            </div>
          )}

          <div className="space-y-2.5">
            {findings.map((finding, idx) => (
              <article
                key={`${finding.check}-${finding.title}-${idx}`}
                className={`rounded-2xl border p-3.5 text-xs flex items-start justify-between gap-3 ${
                  finding.severity === 'blocker'
                    ? 'border-red-200 bg-red-50/60'
                    : finding.severity === 'warning'
                    ? 'border-amber-200 bg-amber-50/60'
                    : 'border-emerald-200 bg-emerald-50/40'
                }`}
              >
                <div className="flex items-start gap-2.5">
                  {finding.severity === 'blocker' ? (
                    <ShieldAlert className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
                  ) : finding.severity === 'warning' ? (
                    <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                  ) : (
                    <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  )}
                  <div>
                    <div className="font-bold text-ink-900">{finding.title}</div>
                    <p className="text-ink-600 mt-0.5">{finding.message}</p>
                  </div>
                </div>
                {finding.action_path && (
                  onActionPath ? (
                    <button
                      type="button"
                      onClick={() => onActionPath(finding)}
                      className="text-xs font-bold text-brand-600 hover:underline shrink-0"
                    >
                      {finding.action_label || 'Fix'}
                    </button>
                  ) : (
                    <Link className="text-xs font-bold text-brand-600 hover:underline shrink-0" to={finding.action_path}>
                      {finding.action_label || 'Fix'}
                    </Link>
                  )
                )}
              </article>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
