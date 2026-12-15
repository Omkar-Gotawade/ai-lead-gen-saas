import { useState, useEffect, useCallback } from 'react'
import { adminAPI } from '../api'
import { useToast } from '../context/ToastContext'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import AdminAccountsPanel from '../components/AdminAccountsPanel'
import {
  ShieldCheck,
  RefreshCw,
  CheckCircle2,
  XCircle,
  Clock,
  Sparkles,
  Copy,
  Check,
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Inbox,
} from 'lucide-react'

const STATUS_FILTERS = [
  { key: '', label: 'All' },
  { key: 'pending', label: 'Pending' },
  { key: 'approved', label: 'Approved' },
  { key: 'rejected', label: 'Rejected' },
  { key: 'activated', label: 'Activated' },
]

const STATUS_BADGE = {
  pending: 'bg-amber-500/15 text-amber-600 dark:text-amber-300 border-amber-500/30',
  approved: 'bg-indigo-500/15 text-indigo-600 dark:text-indigo-300 border-indigo-500/30',
  rejected: 'bg-rose-500/15 text-rose-600 dark:text-rose-300 border-rose-500/30',
  activated: 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-300 border-emerald-500/30',
}

export default function AdminConsole() {
  const { showToast } = useToast()

  const [activeTab, setActiveTab] = useState('early-access')
  const [statusFilter, setStatusFilter] = useState('pending')
  const [page, setPage] = useState(1)
  const pageSize = 20

  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const [selected, setSelected] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [actionLoading, setActionLoading] = useState(false)
  const [rejectionReason, setRejectionReason] = useState('')
  const [showRejectBox, setShowRejectBox] = useState(false)
  const [lastApprovalDelivery, setLastApprovalDelivery] = useState(null)
  const [copiedLink, setCopiedLink] = useState(false)

  const loadApplications = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await adminAPI.listEarlyAccess({
        ...(statusFilter ? { status: statusFilter } : {}),
        page,
        page_size: pageSize,
      })
      const fetched = res.data?.items || []
      setItems(fetched)
      setTotal(res.data?.total ?? 0)
      if (fetched.length > 0 && (!selected || !fetched.some((i) => i.id === selected.id))) {
        setSelected(fetched[0])
        setShowRejectBox(false)
        setRejectionReason('')
        setLastApprovalDelivery(null)
      } else if (fetched.length === 0) {
        setSelected(null)
      }
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to load early access applications.')
    } finally {
      setLoading(false)
    }
  }, [statusFilter, page])

  useEffect(() => {
    loadApplications()
  }, [loadApplications])

  const handleSelect = async (app) => {
    setSelected(app)
    setShowRejectBox(false)
    setRejectionReason('')
    setLastApprovalDelivery(null)
    setDetailLoading(true)
    try {
      const res = await adminAPI.getEarlyAccess(app.id)
      setSelected(res.data)
    } catch {
      // Keep list row if detail refresh fails
    } finally {
      setDetailLoading(false)
    }
  }

  const handleApprove = async () => {
    if (!selected || selected.status !== 'pending') return
    setActionLoading(true)
    try {
      const res = await adminAPI.approveEarlyAccess(selected.id)
      const updated = res.data?.application
      setSelected(updated)
      setLastApprovalDelivery({
        status: res.data?.delivery_status,
        devInviteLink: res.data?.dev_invite_link || null,
      })
      showToast('Application approved and invitation generated.', 'success')
      await loadApplications()
    } catch (err) {
      showToast(err.response?.data?.detail || 'Failed to approve application.', 'error')
    } finally {
      setActionLoading(false)
    }
  }

  const handleReject = async (e) => {
    e.preventDefault()
    if (!selected || selected.status !== 'pending') return
    setActionLoading(true)
    try {
      const res = await adminAPI.rejectEarlyAccess(selected.id, rejectionReason.trim() || undefined)
      setSelected(res.data?.application)
      setShowRejectBox(false)
      setRejectionReason('')
      setLastApprovalDelivery(null)
      showToast('Application rejected.', 'success')
      await loadApplications()
    } catch (err) {
      showToast(err.response?.data?.detail || 'Failed to reject application.', 'error')
    } finally {
      setActionLoading(false)
    }
  }

  const handleResendInvite = async () => {
    if (!selected || selected.status !== 'approved') return
    setActionLoading(true)
    try {
      const res = await adminAPI.resendEarlyAccessInvite(selected.id)
      setSelected(res.data?.application)
      setLastApprovalDelivery({
        status: res.data?.delivery_status,
        devInviteLink: res.data?.dev_invite_link || null,
      })
      showToast('Invitation rotated and resent.', 'success')
      await loadApplications()
    } catch (err) {
      showToast(err.response?.data?.detail || 'Failed to resend invitation.', 'error')
    } finally {
      setActionLoading(false)
    }
  }

  const copyDevLink = async (link) => {
    try {
      await navigator.clipboard.writeText(link)
      setCopiedLink(true)
      setTimeout(() => setCopiedLink(false), 2000)
    } catch {
      showToast('Could not copy link to clipboard.', 'error')
    }
  }

  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-indigo-500 mb-1">
            <ShieldCheck className="w-4 h-4" />
            Admin Console
          </div>
          <h1 className="text-2xl font-bold text-ink-900">
            {activeTab === 'early-access' ? 'Access Applications' : 'Alpha Accounts & Quotas'}
          </h1>
          <p className="text-sm text-ink-500 mt-0.5">
            {activeTab === 'early-access'
              ? 'Review early access requests, issue single-use invitations, and track onboarding status.'
              : 'Inspect alpha user usage, adjust per-account quota limits, and manage account status.'}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-xl border border-border-subtle bg-surface-1 p-1">
            <button
              type="button"
              onClick={() => setActiveTab('early-access')}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                activeTab === 'early-access'
                  ? 'bg-indigo-600 text-white'
                  : 'text-ink-600 hover:text-ink-900'
              }`}
            >
              Early Access
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('accounts')}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                activeTab === 'accounts'
                  ? 'bg-indigo-600 text-white'
                  : 'text-ink-600 hover:text-ink-900'
              }`}
            >
              Alpha Accounts
            </button>
          </div>

          {activeTab === 'early-access' && (
            <button
              type="button"
              onClick={loadApplications}
              disabled={loading}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold border border-border-subtle bg-surface-1 hover:bg-surface-2 text-ink-700 transition-colors"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          )}
        </div>
      </div>

      {activeTab === 'accounts' ? (
        <AdminAccountsPanel />
      ) : (
        <>

      {/* Filter pills */}
      <div className="flex flex-wrap items-center gap-2">
        {STATUS_FILTERS.map((filter) => {
          const active = statusFilter === filter.key
          return (
            <button
              key={filter.key || 'all'}
              type="button"
              onClick={() => {
                setStatusFilter(filter.key)
                setPage(1)
              }}
              className={`px-3.5 py-1.5 rounded-xl text-xs font-semibold border transition-all ${
                active
                  ? 'bg-indigo-600 text-white border-indigo-600 shadow-sm'
                  : 'bg-surface-1 text-ink-600 border-border-subtle hover:bg-surface-2'
              }`}
            >
              {filter.label}
            </button>
          )
        })}
        <span className="ml-auto text-xs text-ink-500 font-medium">
          {total} {total === 1 ? 'application' : 'applications'}
        </span>
      </div>

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 p-4 flex items-center gap-3 text-sm text-rose-600 dark:text-rose-300">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="glass-card rounded-2xl border border-border-subtle p-12 flex justify-center">
          <LoadingSpinner size="md" text="Loading applications…" />
        </div>
      ) : items.length === 0 ? (
        <div className="glass-card rounded-2xl border border-border-subtle p-12 text-center space-y-2">
          <Inbox className="w-8 h-8 mx-auto text-ink-400" />
          <h3 className="text-sm font-semibold text-ink-900">No applications found</h3>
          <p className="text-xs text-ink-500">
            {statusFilter
              ? `There are currently no ${statusFilter} early access applications.`
              : 'No early access applications have been submitted yet.'}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* Application List */}
          <div className="lg:col-span-7 glass-card rounded-2xl border border-border-subtle overflow-hidden">
            <div className="divide-y divide-border-subtle">
              {items.map((app) => {
                const isSelected = selected?.id === app.id
                return (
                  <button
                    key={app.id}
                    type="button"
                    onClick={() => handleSelect(app)}
                    className={`w-full text-left px-4 py-3.5 transition-colors flex items-start justify-between gap-3 ${
                      isSelected ? 'bg-indigo-500/10' : 'hover:bg-surface-2/60'
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-semibold text-ink-900 truncate">
                          {app.full_name}
                        </span>
                        {app.company_name && (
                          <span className="text-xs text-ink-500 truncate">· {app.company_name}</span>
                        )}
                      </div>
                      <p className="text-xs text-ink-500 truncate mt-0.5">{app.email}</p>
                      <p className="text-[11px] text-ink-400 mt-1">
                        Submitted {new Date(app.created_at).toLocaleString()}
                      </p>
                    </div>
                    <span
                      className={`shrink-0 px-2.5 py-0.5 rounded-full text-[11px] font-semibold border capitalize ${
                        STATUS_BADGE[app.status] || 'bg-surface-2 text-ink-600 border-border-subtle'
                      }`}
                    >
                      {app.status}
                    </span>
                  </button>
                )
              })}
            </div>

            {totalPages > 1 && (
              <div className="px-4 py-3 border-t border-border-subtle flex items-center justify-between text-xs text-ink-500">
                <span>
                  Page {page} of {totalPages}
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="p-1.5 rounded-lg border border-border-subtle disabled:opacity-40 hover:bg-surface-2"
                    aria-label="Previous page"
                  >
                    <ChevronLeft className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={page >= totalPages}
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    className="p-1.5 rounded-lg border border-border-subtle disabled:opacity-40 hover:bg-surface-2"
                    aria-label="Next page"
                  >
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Application Details */}
          <div className="lg:col-span-5 glass-card rounded-2xl border border-border-subtle p-5 space-y-5 h-fit">
            {selected ? (
              <>
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h2 className="text-lg font-bold text-ink-900">{selected.full_name}</h2>
                    <p className="text-xs text-ink-500">{selected.email}</p>
                  </div>
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold border capitalize ${
                      STATUS_BADGE[selected.status] || 'bg-surface-2 text-ink-600 border-border-subtle'
                    }`}
                  >
                    {selected.status}
                  </span>
                </div>

                {detailLoading && (
                  <p className="text-xs text-ink-400">Refreshing details…</p>
                )}

                <dl className="grid grid-cols-1 gap-3 text-xs">
                  <div className="rounded-xl bg-surface-2/60 p-3 border border-border-subtle">
                    <dt className="text-ink-500 font-medium">Company &amp; Role</dt>
                    <dd className="text-ink-900 font-semibold mt-0.5">
                      {[selected.company_name, selected.role].filter(Boolean).join(' · ') || 'Not provided'}
                    </dd>
                  </div>

                  <div className="rounded-xl bg-surface-2/60 p-3 border border-border-subtle">
                    <dt className="text-ink-500 font-medium">Use Case</dt>
                    <dd className="text-ink-800 mt-1 whitespace-pre-wrap leading-relaxed">
                      {selected.use_case || 'No use case provided.'}
                    </dd>
                  </div>

                  <div className="rounded-xl bg-surface-2/60 p-3 border border-border-subtle space-y-1.5">
                    <div className="flex justify-between">
                      <span className="text-ink-500">Submitted</span>
                      <span className="text-ink-800">{new Date(selected.created_at).toLocaleString()}</span>
                    </div>
                    {selected.reviewed_at && (
                      <div className="flex justify-between">
                        <span className="text-ink-500">Reviewed</span>
                        <span className="text-ink-800">{new Date(selected.reviewed_at).toLocaleString()}</span>
                      </div>
                    )}
                    {selected.invite_expires_at && (
                      <div className="flex justify-between">
                        <span className="text-ink-500">Invite Expires</span>
                        <span className="text-ink-800">{new Date(selected.invite_expires_at).toLocaleString()}</span>
                      </div>
                    )}
                    {selected.invite_delivery_status && (
                      <div className="flex justify-between">
                        <span className="text-ink-500">Invite Delivery</span>
                        <span className="font-mono uppercase text-ink-800">{selected.invite_delivery_status}</span>
                      </div>
                    )}
                    {selected.rejection_reason && (
                      <div className="pt-1.5 border-t border-border-subtle">
                        <span className="text-ink-500 block">Rejection Reason</span>
                        <span className="text-rose-600 dark:text-rose-300 mt-0.5 block">
                          {selected.rejection_reason}
                        </span>
                      </div>
                    )}
                  </div>
                </dl>

                {lastApprovalDelivery && (
                  <div className="rounded-xl border border-indigo-500/30 bg-indigo-500/10 p-3.5 text-xs space-y-2">
                    <div className="flex items-center justify-between font-semibold text-indigo-600 dark:text-indigo-300">
                      <span className="inline-flex items-center gap-1.5">
                        <Sparkles className="w-3.5 h-3.5" />
                        Invitation Delivery Status
                      </span>
                      <span className="font-mono uppercase">{lastApprovalDelivery.status}</span>
                    </div>
                    {lastApprovalDelivery.devInviteLink && (
                      <div className="space-y-1.5 pt-1">
                        <p className="text-[11px] text-ink-600">
                          Development-only invite preview link (hidden in production):
                        </p>
                        <div className="flex items-center gap-2">
                          <input
                            type="text"
                            readOnly
                            value={lastApprovalDelivery.devInviteLink}
                            className="flex-1 px-2.5 py-1.5 rounded-lg bg-surface-1 border border-border-subtle font-mono text-[11px] text-ink-800"
                          />
                          <button
                            type="button"
                            onClick={() => copyDevLink(lastApprovalDelivery.devInviteLink)}
                            className="px-2.5 py-1.5 rounded-lg bg-indigo-600 text-white font-semibold inline-flex items-center gap-1"
                          >
                            {copiedLink ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                            {copiedLink ? 'Copied' : 'Copy'}
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {selected.status === 'pending' && (
                  <div className="space-y-3 pt-1">
                    <div className="flex items-center gap-2.5">
                      <button
                        type="button"
                        disabled={actionLoading}
                        onClick={handleApprove}
                        className="flex-1 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold disabled:opacity-50 transition-colors"
                      >
                        <CheckCircle2 className="w-4 h-4" />
                        Approve &amp; Invite
                      </button>
                      <button
                        type="button"
                        disabled={actionLoading}
                        onClick={() => setShowRejectBox((v) => !v)}
                        className="flex-1 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl border border-rose-500/40 text-rose-600 dark:text-rose-300 hover:bg-rose-500/10 text-xs font-semibold disabled:opacity-50 transition-colors"
                      >
                        <XCircle className="w-4 h-4" />
                        Reject
                      </button>
                    </div>

                    {showRejectBox && (
                      <form onSubmit={handleReject} className="space-y-2.5 rounded-xl border border-rose-500/30 bg-rose-500/5 p-3">
                        <label className="block text-xs font-semibold text-ink-700" htmlFor="rejection-reason">
                          Rejection reason (optional)
                        </label>
                        <textarea
                          id="rejection-reason"
                          rows={2}
                          maxLength={1000}
                          value={rejectionReason}
                          onChange={(e) => setRejectionReason(e.target.value)}
                          placeholder="Optional internal note or reason..."
                          className="w-full rounded-xl border border-border-subtle bg-surface-1 px-3 py-2 text-xs text-ink-900 resize-none focus:outline-none focus:ring-2 focus:ring-rose-500/30"
                        />
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => setShowRejectBox(false)}
                            className="px-3 py-1.5 rounded-lg text-xs font-medium text-ink-600 hover:bg-surface-2"
                          >
                            Cancel
                          </button>
                          <button
                            type="submit"
                            disabled={actionLoading}
                            className="px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-rose-600 hover:bg-rose-500 text-white disabled:opacity-50"
                          >
                            Confirm Reject
                          </button>
                        </div>
                      </form>
                    )}
                  </div>
                )}

                {selected.status === 'approved' && (
                  <div className="pt-1">
                    <button
                      type="button"
                      disabled={actionLoading}
                      onClick={handleResendInvite}
                      className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl border border-indigo-500/40 text-indigo-600 dark:text-indigo-300 hover:bg-indigo-500/10 text-xs font-semibold disabled:opacity-50 transition-colors"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${actionLoading ? 'animate-spin' : ''}`} />
                      Rotate &amp; Resend Invitation
                    </button>
                  </div>
                )}

                {selected.status !== 'pending' && (
                  <div className="flex items-center gap-2 text-xs text-ink-500 pt-1">
                    <Clock className="w-3.5 h-3.5" />
                    <span>This application has already been processed ({selected.status}).</span>
                  </div>
                )}
              </>
            ) : null}
          </div>
        </div>
      )}
        </>
      )}
    </div>
  )
}
