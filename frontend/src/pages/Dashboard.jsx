import { useState, useEffect, useCallback } from 'react'
import { Link } from 'react-router-dom'
import {
  Mail,
  Users,
  TrendingUp,
  ShieldCheck,
  ArrowRight,
  Activity,
  Inbox,
  BarChart2,
  AlertTriangle,
  CheckCircle,
  Plus,
} from 'lucide-react'
import api from '../api'
import { useAuth } from '../context/AuthContext'
import Button from '../components/ui/Button'
import Badge from '../components/ui/Badge'
import LoadingSpinner from '../components/ui/LoadingSpinner'

/* ─── Helpers ────────────────────────────────────────────────── */
function getGreeting() {
  const h = new Date().getHours()
  if (h < 12) return 'Good morning'
  if (h < 17) return 'Good afternoon'
  return 'Good evening'
}

function fmt(n) {
  if (n === null || n === undefined) return '—'
  if (n >= 1000) return (n / 1000).toFixed(1) + 'k'
  return String(n)
}

/* ─── Stat Card ─────────────────────────────────────────────── */
function StatCard({ label, value, sub, accent = false, icon: Icon, to }) {
  const inner = (
    <div
      className="relative flex flex-col gap-3 p-5 rounded-xl h-full transition-all duration-200"
      style={{
        background: accent ? 'var(--brand-50)' : 'var(--surface-0)',
        border: accent ? '1px solid var(--brand-200)' : '1px solid var(--border-subtle)',
        boxShadow: '0 2px 12px rgba(0,0,0,0.05)',
      }}
      onMouseEnter={e => {
        e.currentTarget.style.borderColor = accent ? 'var(--brand-300)' : 'var(--border-muted)'
        e.currentTarget.style.transform = 'translateY(-1px)'
      }}
      onMouseLeave={e => {
        e.currentTarget.style.borderColor = accent ? 'var(--brand-200)' : 'var(--border-subtle)'
        e.currentTarget.style.transform = 'translateY(0)'
      }}
    >
      <div className="flex items-start justify-between">
        <span
          className="text-xs font-semibold uppercase tracking-[0.08em]"
          style={{ color: accent ? 'var(--brand-600)' : 'var(--text-muted)' }}
        >
          {label}
        </span>
        {Icon && (
          <span
            className="w-7 h-7 rounded-lg flex items-center justify-center shrink-0"
            style={{
              background: accent ? 'rgba(99,91,255,0.1)' : 'var(--surface-2)',
              color: accent ? 'var(--brand-500)' : 'var(--text-secondary)',
            }}
          >
            <Icon className="w-3.5 h-3.5" strokeWidth={1.75} />
          </span>
        )}
      </div>
      <div>
        <p
          className="text-3xl font-bold tabular-nums leading-none"
          style={{
            fontFamily: 'JetBrains Mono, monospace',
            color: accent ? 'var(--brand-500)' : 'var(--text-primary)',
            letterSpacing: '-0.04em',
          }}
        >
          {value}
        </p>
        {sub && (
          <p className="text-xs mt-1.5" style={{ color: 'var(--text-muted)' }}>
            {sub}
          </p>
        )}
      </div>
    </div>
  )

  if (to) {
    return (
      <Link to={to} className="block h-full">
        {inner}
      </Link>
    )
  }
  return inner
}

/* ─── Quick Action ──────────────────────────────────────────── */
function QuickAction({ icon: Icon, label, desc, to }) {
  return (
    <Link
      to={to}
      className="flex items-center gap-4 p-4 rounded-xl group transition-all duration-150"
      style={{ border: '1px solid var(--border-subtle)', background: 'var(--surface-0)' }}
      onMouseEnter={e => {
        e.currentTarget.style.borderColor = 'var(--brand-400)'
        e.currentTarget.style.background = 'rgba(99,91,255,0.05)'
      }}
      onMouseLeave={e => {
        e.currentTarget.style.borderColor = 'var(--border-subtle)'
        e.currentTarget.style.background = 'var(--surface-0)'
      }}
    >
      <div
        className="w-10 h-10 rounded-xl flex items-center justify-center shrink-0 transition-colors duration-150"
        style={{ background: 'rgba(99,91,255,0.1)', color: 'var(--brand-500)' }}
      >
        <Icon className="w-5 h-5" strokeWidth={1.75} />
      </div>
      <div className="flex-1 min-w-0">
        <p className="text-sm font-medium text-ink-900">{label}</p>
        <p className="text-xs mt-0.5 truncate" style={{ color: 'var(--text-muted)' }}>{desc}</p>
      </div>
      <ArrowRight
        className="w-4 h-4 shrink-0 transition-transform duration-150 group-hover:translate-x-0.5 text-ink-400"
        strokeWidth={1.75}
      />
    </Link>
  )
}

/* ─── Dashboard ─────────────────────────────────────────────── */
export default function Dashboard() {
  const { user } = useAuth()
  const [metrics, setMetrics] = useState(null)
  const [health, setHealth] = useState(null)
  const [mailbox, setMailbox] = useState(null)
  const [loading, setLoading] = useState(true)

  const firstName = user?.full_name?.split(' ')[0] || user?.email?.split('@')[0] || 'there'

  const fetchAll = useCallback(async () => {
    try {
      setLoading(true)
      const [healthRes, mbRes] = await Promise.allSettled([
        api.get('/api/deliverability/health'),
        api.get('/api/email-provider/me'),
      ])
      if (healthRes.status === 'fulfilled') setHealth(healthRes.value.data)
      if (mbRes.status === 'fulfilled' && mbRes.value.data) setMailbox(mbRes.value.data)
    } catch {
      // silently handled
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { fetchAll() }, [fetchAll])

  const deliveryScore = health?.score ?? null
  const scoreVariant = deliveryScore >= 80 ? 'success' : deliveryScore >= 60 ? 'warning' : 'danger'
  const scoreLabel = deliveryScore >= 80 ? 'Good' : deliveryScore >= 60 ? 'Fair' : deliveryScore !== null ? 'At Risk' : 'Unknown'

  if (loading) {
    return (
      <div className="flex h-[50vh] items-center justify-center">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  return (
    <div className="p-6 max-w-[1400px] mx-auto space-y-7 animate-in fade-in slide-in-from-bottom-4 duration-400">

      {/* ── Greeting ── */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium mb-1" style={{ color: '#64748b' }}>
            {getGreeting()}
          </p>
          <h1
            className="text-2xl font-bold tracking-tight text-ink-900"
            style={{ fontFamily: 'Syne, system-ui, sans-serif' }}
          >
            {firstName}
          </h1>
          <p className="text-sm mt-1" style={{ color: '#475569' }}>
            {mailbox
              ? `Sending from ${mailbox.from_email}`
              : 'Connect a mailbox to start sending'}
          </p>
        </div>
        <div className="flex gap-2 shrink-0">
          <Button
            variant="outline"
            size="sm"
            icon={<Users className="w-3.5 h-3.5" />}
            onClick={() => window.location.href = '/leads'}
          >
            Add Leads
          </Button>
          <Button
            size="sm"
            icon={<Mail className="w-3.5 h-3.5" />}
            onClick={() => window.location.href = '/campaigns'}
          >
            New Campaign
          </Button>
        </div>
      </div>

      {/* ── Stats Row ── */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Deliverability"
          value={deliveryScore !== null ? `${deliveryScore}` : '—'}
          sub={`Status: ${scoreLabel}`}
          icon={ShieldCheck}
          accent={deliveryScore !== null && deliveryScore >= 80}
          to="/deliverability"
        />
        <StatCard
          label="Daily Limit"
          value={health?.daily_limit?.limit !== undefined ? fmt(health.daily_limit.limit) : '—'}
          sub={`${fmt(health?.daily_limit?.sent ?? 0)} sent today`}
          icon={Activity}
          to="/deliverability"
        />
        <StatCard
          label="Mailbox"
          value={mailbox ? 'Active' : 'None'}
          sub={mailbox ? `via ${mailbox.provider_type?.toUpperCase()}` : 'Connect one to send'}
          icon={Inbox}
          to="/mailboxes"
        />
        <StatCard
          label="Analytics"
          value="View"
          sub="Open campaign insights"
          icon={BarChart2}
          to="/metrics"
        />
      </div>

      {/* ── Main grid ── */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">

        {/* Quick actions — col 1 */}
        <div className="lg:col-span-1 space-y-4">
          <h2
            className="text-xs font-semibold uppercase tracking-[0.1em]"
            style={{ color: '#64748b' }}
          >
            Quick Actions
          </h2>
          <div className="space-y-2.5">
            <QuickAction
              icon={Users}
              label="Manage leads"
              desc="View, filter and tag your lead database"
              to="/leads"
            />
            <QuickAction
              icon={Search}
              label="Discover leads"
              desc="AI-powered company and contact discovery"
              to="/discover-leads"
            />
            <QuickAction
              icon={Mail}
              label="Campaigns"
              desc="Create and manage outbound sequences"
              to="/campaigns"
            />
            <QuickAction
              icon={Inbox}
              label="Mailboxes"
              desc="Configure and monitor sending accounts"
              to="/mailboxes"
            />
          </div>
        </div>

        {/* Deliverability status — col 2-3 */}
        <div className="lg:col-span-2">
          <h2
            className="text-xs font-semibold uppercase tracking-[0.1em] mb-4"
            style={{ color: '#64748b' }}
          >
            Deliverability Status
          </h2>

          {!mailbox ? (
            /* No mailbox state */
            <div
              className="flex flex-col items-center justify-center py-12 rounded-xl text-center"
              style={{ border: '1px solid var(--border-subtle)', background: 'var(--surface-0)' }}
            >
              <div
                className="w-12 h-12 rounded-full flex items-center justify-center mb-4"
                style={{ background: 'var(--brand-100)', color: 'var(--brand-600)' }}
              >
                <Inbox className="w-6 h-6" strokeWidth={1.5} />
              </div>
              <p className="text-sm font-medium text-ink-900 mb-1">No mailbox connected</p>
              <p className="text-xs mb-5" style={{ color: '#64748b' }}>
                Connect an email account to start monitoring deliverability
              </p>
              <Button
                size="sm"
                icon={<Plus className="w-3.5 h-3.5" />}
                onClick={() => window.location.href = '/mailboxes'}
              >
                Connect Mailbox
              </Button>
            </div>
          ) : (
            <div
              className="rounded-xl overflow-hidden"
              style={{ border: '1px solid var(--border-subtle)', background: 'var(--surface-0)' }}
            >
              {/* Domain header */}
              <div
                className="flex items-center justify-between px-5 py-4"
                style={{ borderBottom: '1px solid var(--border-subtle)' }}
              >
                <div className="flex items-center gap-3">
                  <div
                    className="w-8 h-8 rounded-lg flex items-center justify-center"
                    style={{ background: 'var(--surface-2)', color: '#475569' }}
                  >
                    <ShieldCheck className="w-4 h-4" strokeWidth={1.75} />
                  </div>
                  <div>
                    <p className="text-sm font-medium text-ink-900">{mailbox.from_email.split('@')[1]}</p>
                    <p className="text-xs" style={{ color: '#64748b' }}>{mailbox.from_email}</p>
                  </div>
                </div>
                <Badge variant={scoreVariant} dot>
                  {scoreLabel}
                </Badge>
              </div>

              {/* Checks */}
              {health?.checks && (
                <div>
                  {Object.entries(health.checks).map(([key, check], idx, arr) => (
                    <div
                      key={key}
                      className="flex items-start justify-between gap-4 px-5 py-3"
                      style={{
                        borderBottom: idx < arr.length - 1 ? '1px solid var(--border-subtle)' : 'none',
                      }}
                    >
                      <div className="flex items-start gap-3 min-w-0">
                        {check.status === 'pass' || check.status === 'good' ? (
                          <CheckCircle className="w-4 h-4 shrink-0 mt-0.5 text-emerald-500" strokeWidth={2} />
                        ) : check.status === 'warning' ? (
                          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-500" strokeWidth={2} />
                        ) : (
                          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-red-500" strokeWidth={2} />
                        )}
                        <div className="min-w-0">
                          <p className="text-sm font-medium capitalize" style={{ color: '#334155' }}>
                            {key.replace(/_/g, ' ')}
                          </p>
                          {check.message && (
                            <p className="text-xs mt-0.5 truncate" style={{ color: '#64748b' }}>
                              {check.message}
                            </p>
                          )}
                        </div>
                      </div>
                      {check.implemented === false && (
                        <Badge variant="secondary" size="xs" className="shrink-0">
                          Not set
                        </Badge>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {/* Footer CTA */}
              <div
                className="px-5 py-3 flex justify-end"
                style={{ borderTop: '1px solid var(--border-subtle)' }}
              >
                <Link
                  to="/deliverability"
                  className="text-xs font-medium flex items-center gap-1 transition-colors"
                  style={{ color: 'var(--brand-600)' }}
                  onMouseEnter={e => (e.currentTarget.style.color = 'var(--brand-700)')}
                  onMouseLeave={e => (e.currentTarget.style.color = 'var(--brand-600)')}
                >
                  Full deliverability report
                  <ArrowRight className="w-3 h-3" strokeWidth={2} />
                </Link>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

// eslint-disable-next-line no-undef
const Search = ({ className, strokeWidth }) => (
  <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth || 2} strokeLinecap="round" strokeLinejoin="round">
    <circle cx="11" cy="11" r="8" />
    <path d="m21 21-4.35-4.35" />
  </svg>
)
