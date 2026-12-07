import OutreachTrend from '../components/OutreachTrend'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, Inbox, Mail, MessageSquare, RefreshCw, ShieldCheck } from 'lucide-react'
import api, { leadsAPI } from '../api'
import { getCampaigns } from '../api/campaigns'
import { useAuth } from '../context/AuthContext'
import Button from '../components/ui/Button'
import Skeleton from '../components/ui/Skeleton'
import GettingStartedChecklist from '../components/GettingStartedChecklist'

const numberFormat = new Intl.NumberFormat()
const linkStyle = 'dashboard-link inline-flex items-center gap-1.5 rounded-sm text-sm font-semibold hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-500'

function getSetupAction(mailbox, leadCount, campaigns) {
  if (mailbox === null) {
    return {
      label: 'Connect a mailbox',
      description: 'Add a sending account to get started with outreach.',
      to: '/mailboxes',
    }
  }
  if (mailbox?.configured && leadCount === 0) {
    return {
      label: 'Import leads',
      description: 'Add the contacts you want to reach in your first campaign.',
      to: '/leads',
      discoveryLink: true,
    }
  }
  if (mailbox?.configured && leadCount > 0 && campaigns?.length === 0) {
    return {
      label: 'Create a campaign',
      description: 'Build an email sequence for the leads in your workspace.',
      to: '/campaigns',
    }
  }
}

function requestValue(result) {
  return result.status === 'fulfilled' ? result.value : undefined
}

function MetricCard({ label, value, detail, to, icon: Icon, loading }) {
  return (
    <Link
      to={to}
      className="dashboard-panel dashboard-metric flex min-w-0 flex-col rounded-2xl p-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-500"
    >
      <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-ink-700">
        <span className="dashboard-icon rounded-xl p-2.5">
          <Icon aria-hidden="true" className="h-4 w-4" />
        </span>
        {label}
      </div>
      {loading ? <Skeleton className="h-8 w-20" /> : (
        <>
          <p className="break-words text-2xl font-bold tracking-tight tabular-nums text-ink-900 sm:text-3xl">{value}</p>
          <p className="mt-1 text-sm text-ink-600">{detail}</p>
        </>
      )}
    </Link>
  )
}

export default function Dashboard() {
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [refresh, setRefresh] = useState(0)
  const userId = user?.id

  useEffect(() => {
    if (!userId) return
    const controller = new AbortController()
    const config = { signal: controller.signal, timeout: 10000 }

    async function loadDashboard() {
      const results = await Promise.allSettled([
        api.get('/api/deliverability/health', config).then(response => response.data),
        api.get('/api/email-provider/me', config).then(response => response.data),
        api.get(`/api/metrics/org/${userId}/overview`, config).then(response => response.data),
        leadsAPI.getLeads(1, 1, '', '', '', config).then(response => response.data.total),
        getCampaigns(config),
      ])

      if (controller.signal.aborted) return
      const [health, mailbox, metrics, leadCount, campaigns] = results.map(requestValue)
      setData({
        userId, refresh, health, mailbox, metrics, leadCount, campaigns,
        hasErrors: results.some(result => result.status === 'rejected'),
      })
    }

    loadDashboard()
    return () => controller.abort()
  }, [userId, refresh])

  const current = data?.userId === userId && data?.refresh === refresh ? data : null
  const loading = !current
  const { health, mailbox, metrics, leadCount, campaigns, hasErrors } = current ?? {}
  const setupAction = getSetupAction(mailbox, leadCount, campaigns)
  const firstName = user?.full_name?.trim().split(/\s+/)[0] || user?.email?.split('@')[0]
  const sentToday = health?.daily_limit?.sent
  const dailyLimit = health?.daily_limit?.limit
  const hasSendActivity = metrics?.emails_sent > 0
  const replyRate = hasSendActivity && Number.isFinite(metrics.reply_rate) ? `${metrics.reply_rate}%` : '—'
  const healthScore = Number.isFinite(health?.score) ? `${health.score}/100` : null
  const healthWarnings = health?.warnings ?? []

  let mailboxValue = 'Unavailable'
  let mailboxDetail = 'Couldn’t load mailbox status'
  if (mailbox === null) {
    mailboxValue = 'Not connected'
    mailboxDetail = 'Connect a sending account'
  } else if (mailbox?.configured) {
    mailboxValue = healthScore ?? 'Connected'
    mailboxDetail = healthScore ? 'Deliverability health score' : 'Health score unavailable'
  }

  return (
    <div className="dashboard-workspace" aria-busy={loading}>
      <div className="mx-auto max-w-7xl space-y-5 p-4 sm:space-y-6 sm:p-6 lg:p-8">
        <header className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="font-display text-3xl font-bold tracking-tight text-ink-900 sm:text-4xl">Outreach overview</h1>
            {firstName && <p className="mt-1 text-sm text-ink-600">Welcome, {firstName}.</p>}
          </div>
          <Button
            variant="secondary"
            className="dashboard-panel dashboard-refresh"
            onClick={() => setRefresh(value => value + 1)}
            disabled={loading}
            icon={<RefreshCw aria-hidden="true" className="h-4 w-4" />}
          >
            Refresh
          </Button>
        </header>

        {loading && <p className="sr-only" role="status">Loading dashboard</p>}
        {hasErrors && (
          <div role="status" className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-ink-800">
            Some dashboard data couldn’t load. Select Refresh to retry.
          </div>
        )}

        <div className="dashboard-overview grid gap-4" data-has-trend={Boolean(current && !setupAction)}>
          {current && !setupAction && <OutreachTrend key={userId} userId={userId} />}
          <section aria-label="Outreach metrics" className="dashboard-metrics grid gap-3 sm:grid-cols-3">
            <MetricCard
              label="Emails sent today"
              value={Number.isFinite(sentToday) ? numberFormat.format(sentToday) : '—'}
              detail={Number.isFinite(dailyLimit) ? `${numberFormat.format(dailyLimit)} suggested daily limit` : 'Send totals unavailable'}
              to="/deliverability"
              icon={Mail}
              loading={loading}
            />
            <MetricCard
              label="Reply rate"
              value={replyRate}
              detail={metrics ? (hasSendActivity ? 'Last 30 days' : 'No send activity in the last 30 days') : 'Reply metrics unavailable'}
              to="/metrics"
              icon={MessageSquare}
              loading={loading}
            />
            <MetricCard
              label="Mailbox health"
              value={mailboxValue}
              detail={mailboxDetail}
              to="/mailboxes"
              icon={Inbox}
              loading={loading}
            />
          </section>
        </div>

        <GettingStartedChecklist />

        {setupAction && (
          <section aria-labelledby="dashboard-setup" className="dashboard-panel dashboard-setup flex flex-col gap-4 rounded-2xl p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5">
            <div>
              <h2 id="dashboard-setup" className="text-base font-bold text-ink-900">Set up your first campaign</h2>
              <p className="mt-1 text-sm text-ink-600">{setupAction.description}</p>
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              {setupAction.discoveryLink && <Link to="/discover-leads" className={linkStyle}>Find leads</Link>}
              <Link
                to={setupAction.to}
                className="dashboard-action inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2"
              >
                {setupAction.label} <ArrowRight aria-hidden="true" className="h-4 w-4" />
              </Link>
            </div>
          </section>
        )}

        <div className="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <section aria-labelledby="dashboard-campaigns" className="dashboard-panel min-w-0 rounded-2xl p-4 sm:p-5">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <h2 id="dashboard-campaigns" className="text-base font-bold text-ink-900">Recent campaigns</h2>
              <Link to="/campaigns" className={linkStyle}>
                All campaigns <ArrowRight aria-hidden="true" className="h-4 w-4" />
              </Link>
            </div>
            {loading ? <Skeleton className="h-20 w-full" /> : campaigns?.length > 0 ? (
              <ul className="divide-y divide-border-subtle">
                {campaigns.slice(0, 5).map(campaign => (
                  <li key={campaign.id}>
                    <Link
                      to={`/campaigns/${campaign.id}`}
                      className="flex min-h-12 items-center justify-between gap-3 rounded-sm py-2 text-sm hover:text-brand-600 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-500"
                    >
                      <span className="min-w-0 break-words font-semibold text-ink-900">{campaign.name}</span>
                      <span className="dashboard-status shrink-0 rounded-full px-2.5 py-1 text-xs font-medium capitalize text-ink-700" data-status={campaign.status}>{campaign.status}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <>
                <p className="text-sm text-ink-600">{campaigns ? 'Your outreach journey starts with your first campaign. Define your target audience and let Prosario help you discover relevant prospects.' : 'Couldn’t load campaigns.'}</p>
                {campaigns && <Link to="/campaigns/guided" className={`${linkStyle} mt-3`}>Create campaign</Link>}
              </>
            )}
          </section>

          <section aria-labelledby="dashboard-mailbox" className="dashboard-panel dashboard-mailbox min-w-0 rounded-2xl p-4 sm:p-5">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <h2 id="dashboard-mailbox" className="flex items-center gap-2 text-base font-bold text-ink-900">
                <ShieldCheck aria-hidden="true" className="dashboard-link h-4 w-4" /> Mailbox status
              </h2>
              <Link to="/mailboxes" className={linkStyle}>
                Manage mailboxes <ArrowRight aria-hidden="true" className="h-4 w-4" />
              </Link>
            </div>
            {loading ? <Skeleton className="h-20 w-full" /> : mailbox?.configured ? (
              <div className="space-y-2 text-sm">
                <p className="break-all font-semibold text-ink-900">{mailbox.from_email}</p>
                {!health && <p className="text-ink-600">Couldn’t load deliverability checks.</p>}
                {health?.score_confidence === 'partial' && <p className="text-ink-600">Limited tracking data is available.</p>}
                {healthWarnings.length > 0 && (
                  <ul className="list-disc space-y-1 pl-5 text-ink-800">
                    {healthWarnings.map(warning => <li key={warning}>{warning}</li>)}
                  </ul>
                )}
                {health && <Link to="/deliverability" className={linkStyle}>View deliverability checks</Link>}
              </div>
            ) : (
              <>
                <p className="text-sm text-ink-600">{mailbox === null ? 'Connect a mailbox when you are ready to send. Discovery and drafts work before a mailbox is connected.' : 'Couldn’t load mailbox status.'}</p>
                {mailbox === null && <Link to="/mailboxes" className={`${linkStyle} mt-3`}>Connect mailbox</Link>}
              </>
            )}
          </section>
        </div>
      </div>
    </div>
  )
}
