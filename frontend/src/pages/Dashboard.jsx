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
  CheckCircle2,
  Plus,
  Sparkles,
  Zap,
  RefreshCw,
  Clock,
  Search as SearchIcon,
  ChevronRight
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

/* ─── Modern Stat Card with Micro-Sparkline ──────────────────── */
function StatCard({ label, value, sub, change, trend = 'up', icon: Icon, to, accent = false }) {
  const content = (
    <div className="glass-card rounded-2xl p-5 flex flex-col justify-between h-full relative overflow-hidden group">
      {/* Subtle top ambient glow */}
      {accent && (
        <div className="absolute top-0 left-0 right-0 h-[2px] bg-gradient-to-r from-brand-400 to-brand-600 shadow-[0_0_12px_rgba(99,91,255,0.8)]" />
      )}

      <div className="flex items-start justify-between mb-3">
        <span className="text-xs font-bold text-ink-500 uppercase tracking-wider">
          {label}
        </span>
        {Icon && (
          <div className="w-8 h-8 rounded-xl bg-brand-500/10 text-brand-600 flex items-center justify-center group-hover:scale-110 transition-transform">
            <Icon className="w-4 h-4" />
          </div>
        )}
      </div>

      <div>
        <div className="flex items-baseline gap-2">
          <span className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
            {value}
          </span>
          {change && (
            <span className="text-[11px] font-semibold text-emerald-600 bg-emerald-500/10 px-1.5 py-0.5 rounded-md flex items-center gap-0.5">
              <TrendingUp className="w-3 h-3" /> {change}
            </span>
          )}
        </div>
        {sub && (
          <p className="text-xs text-ink-400 mt-1 font-medium truncate">
            {sub}
          </p>
        )}
      </div>
    </div>
  )

  if (to) {
    return (
      <Link to={to} className="block h-full transition-transform hover:-translate-y-0.5">
        {content}
      </Link>
    )
  }
  return content
}

/* ─── Quick Action Item ─────────────────────────────────────── */
function QuickAction({ icon: Icon, label, desc, to }) {
  return (
    <Link
      to={to}
      className="glass-card flex items-center gap-3.5 p-3.5 rounded-2xl group transition-all"
    >
      <div className="w-10 h-10 rounded-xl bg-brand-500/10 text-brand-600 flex items-center justify-center shrink-0 group-hover:bg-brand-500 group-hover:text-white transition-colors duration-200">
        <Icon className="w-5 h-5" />
      </div>
      <div className="flex-1 min-w-0">
        <p className="text-sm font-bold text-ink-900 leading-tight group-hover:text-brand-600 transition-colors">
          {label}
        </p>
        <p className="text-xs text-ink-400 mt-0.5 truncate">{desc}</p>
      </div>
      <ChevronRight className="w-4 h-4 text-ink-300 group-hover:text-brand-600 group-hover:translate-x-1 transition-all shrink-0" />
    </Link>
  )
}

/* ─── Dashboard Main ────────────────────────────────────────── */
export default function Dashboard() {
  const { user } = useAuth()
  const [health, setHealth] = useState(null)
  const [mailbox, setMailbox] = useState(null)
  const [campaignCount, setCampaignCount] = useState(null)
  const [leadCount, setLeadCount] = useState(null)
  const [loading, setLoading] = useState(true)

  const firstName = user?.full_name?.split(' ')[0] || user?.email?.split('@')[0] || 'there'

  const fetchAll = useCallback(async () => {
    try {
      setLoading(true)
      const [healthRes, mbRes, campaignRes, leadRes] = await Promise.allSettled([
        api.get('/api/deliverability/health'),
        api.get('/api/email-provider/me'),
        api.get('/api/campaigns'),
        api.get('/leads', { params: { page: 1, page_size: 1 } }),
      ])
      if (healthRes.status === 'fulfilled') setHealth(healthRes.value.data)
      if (mbRes.status === 'fulfilled' && mbRes.value.data) setMailbox(mbRes.value.data)
      if (campaignRes.status === 'fulfilled') setCampaignCount(campaignRes.value.data.length)
      if (leadRes.status === 'fulfilled') setLeadCount(leadRes.value.data.total)
    } catch {
      // handled
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { fetchAll() }, [fetchAll])

  const deliveryScore = health?.score
  const scoreLabel = health
    ? health.status === 'good' ? 'Good' : health.status === 'warning' ? 'Needs attention' : 'At risk'
    : 'Not assessed'
  const isNewWorkspace = campaignCount === 0 && leadCount === 0 && !mailbox
  const healthItems = [
    ['Mailbox connection', health?.checks?.provider_connection],
    ['Warm-up guidance', health?.checks?.warmup],
    ['Send success', health?.checks?.send_success],
    ['Bounce rate', health?.checks?.bounce_rate],
    ['Spam complaints', health?.checks?.spam_complaints],
  ]

  if (loading) {
    return (
      <div className="flex h-[50vh] items-center justify-center">
        <LoadingSpinner size="lg" text="Loading real-time outbound metrics..." />
      </div>
    )
  }

  return (
    <div className="p-6 md:p-8 max-w-7xl mx-auto space-y-8 animate-in fade-in duration-300">

      {/* ── Welcome Banner ── */}
      <div className="glass-card rounded-3xl p-6 md:p-8 relative overflow-hidden bg-gradient-to-r from-surface-0 via-surface-0 to-brand-500/5">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-6 relative z-10">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className="text-xs font-bold text-brand-600 uppercase tracking-wider">
                {getGreeting()}
              </span>
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
              <span className="text-xs text-ink-400 font-medium">
                {isNewWorkspace ? 'Your guided setup is ready' : 'Workspace overview'}
              </span>
            </div>
            
            <h1 className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
              {firstName} 👋
            </h1>
            
            <p className="text-sm text-ink-500 mt-1 max-w-xl">
              {mailbox
                ? `A mailbox is connected at ${mailbox.from_email}. Review preflight and deliverability before sending.`
                : 'Build campaigns and explore lead discovery before connecting a mailbox. Sending is gated until setup is complete.'}
            </p>
            <Link to="/getting-started" className="inline-flex items-center gap-1 mt-4 text-xs font-bold text-brand-600 hover:underline">
              {isNewWorkspace ? 'Start the guided setup' : 'Continue setup'} <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        </div>
      </div>

      {/* ── KPI Metric Cards ── */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 md:gap-5">
        <StatCard
          label="Deliverability"
          value={deliveryScore === undefined ? '—' : `${deliveryScore}%`}
          sub={`Status: ${scoreLabel}`}
          icon={ShieldCheck}
          accent={true}
          to="/deliverability"
        />
        <StatCard
          label="Daily Sends"
          value={health?.daily_limit?.limit !== undefined ? fmt(health.daily_limit.limit) : '—'}
          sub={health?.daily_limit ? `${fmt(health.daily_limit.sent)} sent today · advisory limit` : 'Sending history unavailable'}
          icon={Activity}
          to="/deliverability"
        />
        <StatCard
          label="Mailbox Sentinel"
          value={mailbox ? 'Connected' : 'Not set up'}
          sub={mailbox ? `via ${mailbox.provider_type?.toUpperCase()}` : 'Connect a mailbox before launch'}
          icon={Inbox}
          to="/mailboxes"
        />
        <StatCard
          label="Conversion Insights"
          value="—"
          sub="Campaign analytics appear after sending"
          icon={BarChart2}
          to="/metrics"
        />
      </div>

      {/* ── Main Grid ── */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">

        {/* Quick Launchpad — 4 Cols */}
        <div className="lg:col-span-4 space-y-4">
          <div className="flex items-center justify-between px-1">
            <h2 className="text-xs font-bold uppercase tracking-wider text-ink-500">
              Quick Launchpad
            </h2>
            <span className="text-[11px] text-brand-600 font-semibold">Shortcuts</span>
          </div>

          <div className="space-y-3">
            <QuickAction
              icon={SearchIcon}
              label="AI Lead Discovery"
              desc="Search for companies and decision makers"
              to="/discover-leads"
            />
            <QuickAction
              icon={Users}
              label="Manage Contacts"
              desc="Filter, tag and enrich leads"
              to="/leads"
            />
            <QuickAction
              icon={Mail}
              label="Outbound Campaigns"
              desc="Automated multi-step sequences"
              to="/campaigns"
            />
            <QuickAction
              icon={Inbox}
              label="Mailbox Management"
              desc="Configure the sender used at launch"
              to="/mailboxes"
            />
          </div>
        </div>

        {/* Deliverability Sentinel & Health — 8 Cols */}
        <div className="lg:col-span-8 space-y-4">
          <div className="flex items-center justify-between px-1">
            <h2 className="text-xs font-bold uppercase tracking-wider text-ink-500">
              Deliverability Sentinel
            </h2>
            <Link to="/deliverability" className="text-xs text-brand-600 font-semibold flex items-center gap-1 hover:underline">
              View Detailed Audit <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          <div className="glass-card rounded-3xl p-6 space-y-6">
            
            {/* Header with Domain Info */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-5 border-b border-border-subtle">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-2xl bg-emerald-500/10 text-emerald-600 flex items-center justify-center shrink-0">
                  <ShieldCheck className="w-5 h-5" />
                </div>
                <div>
                  <div className="text-base font-bold text-ink-900">
                    {mailbox ? mailbox.from_email.split('@')[1] : 'No sender domain configured'}
                  </div>
                  <div className="text-xs text-ink-400">
                    {mailbox ? mailbox.from_email : 'No sending mailbox connected'}
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-3">
                <span className={`px-3 py-1 rounded-full font-semibold text-xs flex items-center gap-1.5 ${
                  health?.status === 'good'
                    ? 'bg-emerald-500/10 text-emerald-600'
                    : health?.status === 'warning'
                      ? 'bg-amber-500/10 text-amber-600'
                      : health?.status === 'critical'
                        ? 'bg-red-500/10 text-red-600'
                        : 'bg-surface-2 text-ink-500'
                }`}>
                  <span className="w-2 h-2 rounded-full bg-current" />
                  {deliveryScore === undefined ? 'Health not assessed' : `Score: ${deliveryScore}/100 (${scoreLabel})`}
                </span>
              </div>
            </div>

            {/* Health Checklist Items */}
            {health ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                {healthItems.map(([name, check]) => {
                  const passed = check?.status === 'pass'
                  const failed = check?.status === 'fail'
                  const caution = check?.status === 'warning'
                  return (
                    <div key={name} className="p-3.5 rounded-2xl bg-surface-1 border border-border-subtle flex items-start gap-3">
                      <div className={`w-6 h-6 rounded-lg flex items-center justify-center shrink-0 mt-0.5 ${
                        passed ? 'bg-emerald-500/10 text-emerald-600' : failed ? 'bg-red-500/10 text-red-600' : caution ? 'bg-amber-500/10 text-amber-600' : 'bg-surface-2 text-ink-500'
                      }`}>
                        {failed ? <AlertTriangle className="w-4 h-4" /> : <CheckCircle2 className="w-4 h-4" />}
                      </div>
                      <div className="min-w-0">
                        <div className="font-bold text-ink-900 text-xs">{name}</div>
                        <div className={`text-[11px] font-medium capitalize ${
                          passed ? 'text-emerald-600' : failed ? 'text-red-600' : caution ? 'text-amber-600' : 'text-ink-500'
                        }`}>{check?.status || 'unknown'}</div>
                        <div className="text-[10px] text-ink-400 mt-0.5">{check?.message || 'Check unavailable'}</div>
                      </div>
                    </div>
                  )
                })}
              </div>
            ) : (
              <p className="text-xs text-ink-500">Measured sending-health information is unavailable right now. Retry or open the deliverability page for details.</p>
            )}

            {/* Bottom Warmup Tracker */}
            <div className="pt-2 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-ink-500 bg-surface-1/50 p-4 rounded-2xl border border-border-subtle">
              <div className="flex items-center gap-2">
                <Clock className="w-4 h-4 text-brand-600" />
                <span>
                  Daily volume: <strong>{health?.daily_limit ? `${health.daily_limit.sent} / ${health.daily_limit.limit}` : 'not available'}</strong>
                  {health?.daily_limit?.note ? ` · ${health.daily_limit.note}` : ''}
                </span>
              </div>
              <Link 
                to="/deliverability"
                className="text-brand-600 font-bold hover:underline shrink-0"
              >
                Configure Warmup →
              </Link>
            </div>

          </div>
        </div>

      </div>

    </div>
  )
}
