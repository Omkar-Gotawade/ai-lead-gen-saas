import { useState, useEffect, useCallback } from 'react'
import { Link } from 'react-router-dom'
import {
  Database,
  Mail,
  Radar,
  Sparkles,
  SendHorizontal,
  ListOrdered,
  RefreshCw,
  AlertTriangle,
  Clock,
  ArrowUpRight,
} from 'lucide-react'
import { usageAPI } from '../api'
import { extractApiError } from '../utils/apiError'
import Button from '../components/ui/Button'
import Skeleton from '../components/ui/Skeleton'

function formatUtcTimestamp(iso) {
  if (!iso) return 'Unavailable'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return String(iso)
  return `${date.toISOString().replace('T', ' ').slice(0, 16)} UTC`
}

function getRatio(used, limit) {
  if (typeof limit !== 'number' || limit <= 0) {
    return used > 0 ? 100 : 0
  }
  return Math.min(100, Math.round((used / limit) * 100))
}

function getBarColor(pct) {
  if (pct >= 95) return 'bg-rose-500'
  if (pct >= 80) return 'bg-amber-500'
  return 'bg-indigo-600'
}

function ResourceCard({
  title,
  icon: Icon,
  used,
  limit,
  remaining,
  unitLabel,
  resetAt,
  breakdown,
  actionTo,
  actionLabel,
}) {
  const hasLimit = typeof limit === 'number'
  const pct = getRatio(used, limit)
  const barColor = getBarColor(pct)

  return (
    <div className="dashboard-panel p-5 flex flex-col justify-between gap-4">
      <div className="space-y-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="dashboard-icon w-10 h-10 rounded-xl flex items-center justify-center shrink-0">
              <Icon className="w-5 h-5 text-indigo-500" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-ink-900">{title}</h2>
              <p className="text-xs text-ink-500">{unitLabel}</p>
            </div>
          </div>
          <span
            className={`text-xs font-semibold px-2.5 py-1 rounded-lg border ${
              pct >= 95
                ? 'bg-rose-500/10 text-rose-600 dark:text-rose-300 border-rose-500/30'
                : pct >= 80
                  ? 'bg-amber-500/10 text-amber-600 dark:text-amber-300 border-amber-500/30'
                  : 'bg-surface-2 text-ink-700 border-border-subtle'
            }`}
          >
            {pct}% used
          </span>
        </div>

        <div>
          <div className="flex items-baseline justify-between mb-2">
            <div className="text-2xl font-bold text-ink-900 tabular-nums">
              {typeof used === 'number' ? used.toLocaleString() : 'Unavailable'}
              <span className="text-sm font-medium text-ink-500 ml-1">
                / {hasLimit ? limit.toLocaleString() : 'Unavailable'}
              </span>
            </div>
            <div className="text-xs font-medium text-ink-600 tabular-nums">
              {typeof remaining === 'number'
                ? `${remaining.toLocaleString()} remaining`
                : 'Remaining unavailable'}
            </div>
          </div>

          <div className="w-full h-2 rounded-full bg-surface-2 overflow-hidden">
            <div
              className={`h-full rounded-full transition-all duration-300 ${barColor}`}
              style={{ width: `${pct}%` }}
            />
          </div>
        </div>

        {breakdown && breakdown.length > 0 && (
          <div className="grid grid-cols-2 gap-2 pt-2 border-t border-border-subtle">
            {breakdown.map((item) => (
              <div key={item.label} className="rounded-xl bg-surface-2/60 px-3 py-2">
                <div className="text-[11px] text-ink-500">{item.label}</div>
                <div className="text-sm font-semibold text-ink-900 tabular-nums">
                  {typeof item.value === 'number' ? item.value.toLocaleString() : 'Unavailable'}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="flex items-center justify-between gap-2 pt-2 border-t border-border-subtle text-xs text-ink-500">
        {resetAt ? (
          <span className="inline-flex items-center gap-1.5">
            <Clock className="w-3.5 h-3.5 shrink-0" />
            Resets {formatUtcTimestamp(resetAt)}
          </span>
        ) : (
          <span>Capacity cap</span>
        )}
        {actionTo && (
          <Link
            to={actionTo}
            className="inline-flex items-center gap-1 font-semibold text-indigo-600 dark:text-indigo-400 hover:underline"
          >
            {actionLabel}
            <ArrowUpRight className="w-3.5 h-3.5" />
          </Link>
        )}
      </div>
    </div>
  )
}

export default function UsageDashboard() {
  const [usage, setUsage] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadUsage = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await usageAPI.getMyUsage()
      setUsage(res.data)
    } catch (err) {
      setError(extractApiError(err, 'Failed to load usage and quota limits.'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadUsage()
  }, [loadUsage])

  if (loading) {
    return (
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <Skeleton className="h-8 w-56" />
          <Skeleton className="h-9 w-24" />
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {[...Array(6)].map((_, idx) => (
            <Skeleton key={idx} className="h-52 w-full rounded-2xl" />
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-ink-900">Usage & Quotas</h1>
          <p className="text-sm text-ink-500 mt-0.5">
            Real-time account consumption, active reservations, and UTC reset windows.
          </p>
        </div>

        <Button
          variant="secondary"
          size="sm"
          onClick={loadUsage}
          disabled={loading}
          className="inline-flex items-center gap-2 self-start sm:self-auto"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </Button>
      </div>

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 p-4 flex items-center justify-between gap-3 text-sm text-rose-600 dark:text-rose-300">
          <div className="flex items-center gap-3">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
          <Button variant="secondary" size="sm" onClick={loadUsage}>
            Retry
          </Button>
        </div>
      )}

      {usage && (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          <ResourceCard
            title="Lead Storage"
            icon={Database}
            used={usage.stored_leads}
            limit={usage.max_stored_leads}
            remaining={usage.stored_leads_remaining}
            unitLabel="Total stored leads in workspace"
            actionTo="/leads"
            actionLabel="Manage leads"
          />

          <ResourceCard
            title="Email Sending"
            icon={Mail}
            used={usage.emails_sent}
            limit={usage.email_limit}
            remaining={usage.emails_remaining}
            unitLabel={`Period (${usage.period_type || 'daily'})`}
            resetAt={usage.email_reset_at}
            actionTo="/campaigns"
            actionLabel="View campaigns"
          />

          <ResourceCard
            title="Lead Discovery"
            icon={Radar}
            used={usage.discovery_used}
            limit={usage.monthly_discovery_limit}
            remaining={usage.discovery_remaining}
            unitLabel="Monthly discovered & reserved leads"
            resetAt={usage.discovery_reset_at}
            breakdown={[
              { label: 'Committed', value: usage.discovery_committed },
              { label: 'Active reservations', value: usage.discovery_reserved },
            ]}
            actionTo="/discover-leads"
            actionLabel="Discover leads"
          />

          <ResourceCard
            title="AI Generations"
            icon={Sparkles}
            used={usage.ai_generations_used}
            limit={usage.daily_ai_generation_limit}
            remaining={usage.ai_generations_remaining}
            unitLabel="Daily AI research & email generations"
            resetAt={usage.ai_reset_at}
            breakdown={[
              { label: 'Committed', value: usage.ai_generations_committed },
              { label: 'Active reservations', value: usage.ai_generations_reserved },
            ]}
          />

          <ResourceCard
            title="Active Campaigns"
            icon={SendHorizontal}
            used={usage.active_campaigns}
            limit={usage.max_active_campaigns}
            remaining={usage.active_campaigns_remaining}
            unitLabel="Concurrent active or sending campaigns"
            actionTo="/campaigns"
            actionLabel="Open campaigns"
          />

          <ResourceCard
            title="Sequence Steps"
            icon={ListOrdered}
            used={usage.max_campaign_steps_used}
            limit={usage.max_sequence_steps}
            remaining={Math.max(0, (usage.max_sequence_steps ?? 0) - (usage.max_campaign_steps_used ?? 0))}
            unitLabel="Highest step count on a campaign vs per-campaign cap"
            actionTo="/campaigns"
            actionLabel="Edit sequences"
          />
        </div>
      )}
    </div>
  )
}
