import { useState, useEffect, useCallback } from 'react'
import {
  Search,
  RefreshCw,
  AlertTriangle,
  Users,
  ChevronLeft,
  ChevronRight,
  Sliders,
  UserX,
  UserCheck,
  Save,
} from 'lucide-react'
import { adminAPI } from '../api'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../context/ToastContext'
import { extractApiError } from '../utils/apiError'
import LoadingSpinner from './ui/LoadingSpinner'
import ConfirmDialog from './ui/ConfirmDialog'

const STATUS_OPTIONS = [
  { key: '', label: 'All statuses' },
  { key: 'active', label: 'Active' },
  { key: 'suspended', label: 'Suspended' },
]

const ROLE_OPTIONS = [
  { key: '', label: 'All roles' },
  { key: 'user', label: 'User' },
  { key: 'admin', label: 'Admin' },
]

const QUOTA_FIELDS = [
  { key: 'email_limit_per_period', label: 'Emails / day', max: 5000 },
  { key: 'max_active_campaigns', label: 'Active campaigns', max: 100 },
  { key: 'max_stored_leads', label: 'Stored leads', max: 100000 },
  { key: 'monthly_discovery_limit', label: 'Monthly discovery', max: 50000 },
  { key: 'max_sequence_steps', label: 'Steps / campaign', max: 20 },
  { key: 'daily_ai_generation_limit', label: 'AI generations / day', max: 5000 },
]

function mapUsageToForm(usage) {
  if (!usage) return {}
  return {
    email_limit_per_period: String(usage.configured_email_limit ?? usage.email_limit ?? 0),
    max_active_campaigns: String(usage.max_active_campaigns ?? 0),
    max_stored_leads: String(usage.max_stored_leads ?? 0),
    monthly_discovery_limit: String(usage.monthly_discovery_limit ?? 0),
    max_sequence_steps: String(usage.max_sequence_steps ?? 0),
    daily_ai_generation_limit: String(usage.daily_ai_generation_limit ?? 0),
  }
}

export default function AdminAccountsPanel() {
  const { user: currentUser } = useAuth()
  const { showToast } = useToast()

  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [page, setPage] = useState(1)
  const pageSize = 20

  const [accounts, setAccounts] = useState([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const [selectedId, setSelectedId] = useState(null)
  const [detail, setDetail] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)

  const [quotaForm, setQuotaForm] = useState({})
  const [savingQuotas, setSavingQuotas] = useState(false)

  const [confirmTarget, setConfirmTarget] = useState(null)
  const [updatingStatus, setUpdatingStatus] = useState(false)

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(search.trim())
      setPage(1)
    }, 250)
    return () => clearTimeout(timer)
  }, [search])

  const loadAccountDetail = useCallback(async (userId) => {
    if (!userId) {
      setDetail(null)
      return
    }
    setDetailLoading(true)
    try {
      const res = await adminAPI.getAccountDetail(userId)
      setDetail(res.data)
      setQuotaForm(mapUsageToForm(res.data?.usage))
    } catch (err) {
      showToast(extractApiError(err, 'Failed to load account details.'), 'error')
    } finally {
      setDetailLoading(false)
    }
  }, [showToast])

  const loadAccounts = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await adminAPI.listAccounts({
        ...(debouncedSearch ? { search: debouncedSearch } : {}),
        ...(statusFilter ? { status: statusFilter } : {}),
        ...(roleFilter ? { role: roleFilter } : {}),
        page,
        page_size: pageSize,
      })
      const fetched = res.data?.items || []
      setAccounts(fetched)
      setTotal(res.data?.total ?? 0)

      if (fetched.length === 0) {
        setSelectedId(null)
        setDetail(null)
      } else if (!selectedId || !fetched.some((a) => a.id === selectedId)) {
        const firstId = fetched[0].id
        setSelectedId(firstId)
        loadAccountDetail(firstId)
      }
    } catch (err) {
      setError(extractApiError(err, 'Failed to load accounts.'))
    } finally {
      setLoading(false)
    }
  }, [debouncedSearch, statusFilter, roleFilter, page, selectedId, loadAccountDetail])

  useEffect(() => {
    loadAccounts()
  }, [loadAccounts])

  const handleSelectAccount = (account) => {
    setSelectedId(account.id)
    loadAccountDetail(account.id)
  }

  const handleSaveQuotas = async (e) => {
    e.preventDefault()
    if (!detail?.account?.id) return

    const payload = {}
    for (const field of QUOTA_FIELDS) {
      const raw = quotaForm[field.key]
      const parsed = Number(raw)
      if (!Number.isInteger(parsed) || parsed < 0 || parsed > field.max) {
        showToast(`${field.label} must be an integer between 0 and ${field.max}.`, 'error')
        return
      }
      payload[field.key] = parsed
    }

    setSavingQuotas(true)
    try {
      const res = await adminAPI.updateAccountQuotas(detail.account.id, payload)
      setDetail((prev) => (prev ? { ...prev, usage: res.data } : prev))
      setQuotaForm(mapUsageToForm(res.data))
      showToast('Account quotas updated.', 'success')
    } catch (err) {
      showToast(extractApiError(err, 'Failed to update account quotas.'), 'error')
    } finally {
      setSavingQuotas(false)
    }
  }

  const handleConfirmStatusChange = async () => {
    if (!confirmTarget) return
    const nextActive = !confirmTarget.is_active
    setUpdatingStatus(true)
    try {
      const res = await adminAPI.updateAccountStatus(confirmTarget.id, {
        is_active: nextActive,
        confirm: true,
      })
      const updated = res.data
      setAccounts((prev) => prev.map((acc) => (acc.id === updated.id ? updated : acc)))
      setDetail((prev) => (prev && prev.account?.id === updated.id ? { ...prev, account: updated } : prev))
      showToast(
        updated.is_active ? `Reactivated ${updated.email}` : `Suspended ${updated.email}`,
        'success'
      )
      setConfirmTarget(null)
    } catch (err) {
      showToast(extractApiError(err, 'Failed to update account status.'), 'error')
    } finally {
      setUpdatingStatus(false)
    }
  }

  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const selectedAccount = detail?.account
  const selectedUsage = detail?.usage
  const isSelf = selectedAccount && currentUser && selectedAccount.id === currentUser.id

  return (
    <div className="space-y-5">
      {/* Search & Filters */}
      <div className="flex flex-col md:flex-row md:items-center gap-3">
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 text-ink-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by email or name..."
            className="w-full pl-10 pr-3.5 py-2 rounded-xl border border-border-subtle bg-surface-1 text-sm text-ink-900 placeholder:text-ink-400 focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value)
              setPage(1)
            }}
            className="px-3 py-2 rounded-xl border border-border-subtle bg-surface-1 text-xs font-semibold text-ink-700 focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
          >
            {STATUS_OPTIONS.map((opt) => (
              <option key={opt.key || 'all-status'} value={opt.key}>
                {opt.label}
              </option>
            ))}
          </select>

          <select
            value={roleFilter}
            onChange={(e) => {
              setRoleFilter(e.target.value)
              setPage(1)
            }}
            className="px-3 py-2 rounded-xl border border-border-subtle bg-surface-1 text-xs font-semibold text-ink-700 focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
          >
            {ROLE_OPTIONS.map((opt) => (
              <option key={opt.key || 'all-role'} value={opt.key}>
                {opt.label}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={loadAccounts}
            disabled={loading}
            className="inline-flex items-center gap-2 px-3 py-2 rounded-xl text-xs font-semibold border border-border-subtle bg-surface-1 hover:bg-surface-2 text-ink-700 transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>

        <span className="md:ml-auto text-xs text-ink-500 font-medium">
          {total} {total === 1 ? 'account' : 'accounts'}
        </span>
      </div>

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 p-4 flex items-center gap-3 text-sm text-rose-600 dark:text-rose-300">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="py-16 flex justify-center">
          <LoadingSpinner />
        </div>
      ) : accounts.length === 0 ? (
        <div className="rounded-2xl border border-border-subtle bg-surface-1 p-12 text-center">
          <Users className="w-8 h-8 text-ink-400 mx-auto mb-3" />
          <p className="text-sm font-semibold text-ink-900">No matching accounts</p>
          <p className="text-xs text-ink-500 mt-1">
            Adjust the search or filter criteria to inspect alpha user accounts.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* Account List */}
          <div className="lg:col-span-5 rounded-2xl border border-border-subtle bg-surface-1 overflow-hidden flex flex-col">
            <div className="divide-y divide-border-subtle">
              {accounts.map((account) => {
                const isSelected = selectedId === account.id
                return (
                  <button
                    key={account.id}
                    type="button"
                    onClick={() => handleSelectAccount(account)}
                    className={`w-full text-left px-4 py-3.5 transition-colors flex items-start justify-between gap-3 ${
                      isSelected ? 'bg-indigo-500/10' : 'hover:bg-surface-2/60'
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="text-sm font-semibold text-ink-900 truncate">
                        {account.full_name || account.email}
                      </div>
                      <div className="text-xs text-ink-500 truncate mt-0.5">{account.email}</div>
                      <div className="text-[11px] text-ink-400 mt-1">
                        Joined {new Date(account.created_at).toLocaleDateString()}
                      </div>
                    </div>

                    <div className="flex flex-col items-end gap-1 shrink-0">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border ${
                          account.is_active
                            ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-300 border-emerald-500/30'
                            : 'bg-rose-500/15 text-rose-600 dark:text-rose-300 border-rose-500/30'
                        }`}
                      >
                        {account.is_active ? 'Active' : 'Suspended'}
                      </span>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-surface-2 text-ink-600 border border-border-subtle uppercase">
                        {account.role}
                      </span>
                    </div>
                  </button>
                )
              })}
            </div>

            {totalPages > 1 && (
              <div className="mt-auto px-4 py-3 border-t border-border-subtle flex items-center justify-between text-xs text-ink-500">
                <span>
                  Page {page} of {totalPages}
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="p-1.5 rounded-lg border border-border-subtle disabled:opacity-40 hover:bg-surface-2"
                  >
                    <ChevronLeft className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={page >= totalPages}
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    className="p-1.5 rounded-lg border border-border-subtle disabled:opacity-40 hover:bg-surface-2"
                  >
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Account Detail & Quota Controls */}
          <div className="lg:col-span-7 rounded-2xl border border-border-subtle bg-surface-1 p-5 space-y-5">
            {detailLoading ? (
              <div className="py-12 flex justify-center">
                <LoadingSpinner />
              </div>
            ) : selectedAccount ? (
              <>
                <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3 pb-4 border-b border-border-subtle">
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <h2 className="text-lg font-bold text-ink-900">
                        {selectedAccount.full_name || selectedAccount.email}
                      </h2>
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${
                          selectedAccount.is_active
                            ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-300 border-emerald-500/30'
                            : 'bg-rose-500/15 text-rose-600 dark:text-rose-300 border-rose-500/30'
                        }`}
                      >
                        {selectedAccount.is_active ? 'Active' : 'Suspended'}
                      </span>
                      <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-surface-2 text-ink-600 border border-border-subtle uppercase">
                        {selectedAccount.role}
                      </span>
                    </div>
                    <p className="text-xs text-ink-500 mt-1">{selectedAccount.email}</p>
                    <p className="text-[11px] text-ink-400 mt-0.5">
                      Created {new Date(selectedAccount.created_at).toLocaleString()}
                    </p>
                  </div>

                  <button
                    type="button"
                    disabled={updatingStatus || (isSelf && selectedAccount.is_active)}
                    onClick={() => setConfirmTarget(selectedAccount)}
                    title={
                      isSelf && selectedAccount.is_active
                        ? 'You cannot suspend your own account'
                        : undefined
                    }
                    className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold border transition-colors disabled:opacity-50 ${
                      selectedAccount.is_active
                        ? 'border-rose-500/40 text-rose-600 dark:text-rose-300 hover:bg-rose-500/10'
                        : 'border-emerald-500/40 text-emerald-600 dark:text-emerald-300 hover:bg-emerald-500/10'
                    }`}
                  >
                    {selectedAccount.is_active ? (
                      <>
                        <UserX className="w-3.5 h-3.5" />
                        Suspend Account
                      </>
                    ) : (
                      <>
                        <UserCheck className="w-3.5 h-3.5" />
                        Reactivate Account
                      </>
                    )}
                  </button>
                </div>

                {/* Live Usage Overview */}
                {selectedUsage && (
                  <div className="space-y-2.5">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-500">
                      Current Usage vs Limits
                    </h3>
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                      <div className="rounded-xl bg-surface-2/60 p-3">
                        <div className="text-[11px] text-ink-500">Stored leads</div>
                        <div className="text-sm font-bold text-ink-900 tabular-nums mt-0.5">
                          {selectedUsage.stored_leads} / {selectedUsage.max_stored_leads}
                        </div>
                      </div>
                      <div className="rounded-xl bg-surface-2/60 p-3">
                        <div className="text-[11px] text-ink-500">Emails today</div>
                        <div className="text-sm font-bold text-ink-900 tabular-nums mt-0.5">
                          {selectedUsage.emails_sent} / {selectedUsage.email_limit}
                        </div>
                        {typeof selectedUsage.configured_email_limit === 'number' &&
                          selectedUsage.email_limit < selectedUsage.configured_email_limit && (
                            <div className="text-[10px] text-amber-600 dark:text-amber-300 mt-0.5">
                              Capped by warmup ({selectedUsage.configured_email_limit} configured)
                            </div>
                          )}
                      </div>
                      <div className="rounded-xl bg-surface-2/60 p-3">
                        <div className="text-[11px] text-ink-500">Monthly discovery</div>
                        <div className="text-sm font-bold text-ink-900 tabular-nums mt-0.5">
                          {selectedUsage.discovery_used} / {selectedUsage.monthly_discovery_limit}
                        </div>
                        <div className="text-[10px] text-ink-500 mt-0.5">
                          {selectedUsage.discovery_reserved} reserved
                        </div>
                      </div>
                      <div className="rounded-xl bg-surface-2/60 p-3">
                        <div className="text-[11px] text-ink-500">AI generations today</div>
                        <div className="text-sm font-bold text-ink-900 tabular-nums mt-0.5">
                          {selectedUsage.ai_generations_used} / {selectedUsage.daily_ai_generation_limit}
                        </div>
                        <div className="text-[10px] text-ink-500 mt-0.5">
                          {selectedUsage.ai_generations_reserved} reserved
                        </div>
                      </div>
                      <div className="rounded-xl bg-surface-2/60 p-3">
                        <div className="text-[11px] text-ink-500">Active campaigns</div>
                        <div className="text-sm font-bold text-ink-900 tabular-nums mt-0.5">
                          {selectedUsage.active_campaigns} / {selectedUsage.max_active_campaigns}
                        </div>
                      </div>
                      <div className="rounded-xl bg-surface-2/60 p-3">
                        <div className="text-[11px] text-ink-500">Max steps used</div>
                        <div className="text-sm font-bold text-ink-900 tabular-nums mt-0.5">
                          {selectedUsage.max_campaign_steps_used} / {selectedUsage.max_sequence_steps}
                        </div>
                      </div>
                    </div>
                  </div>
                )}

                {/* Quota Override Form */}
                <form onSubmit={handleSaveQuotas} className="space-y-3 pt-2 border-t border-border-subtle">
                  <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-ink-500">
                    <Sliders className="w-3.5 h-3.5" />
                    Per-Account Quota Overrides
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {QUOTA_FIELDS.map((field) => (
                      <label key={field.key} className="block space-y-1">
                        <span className="text-xs font-medium text-ink-700">{field.label}</span>
                        <input
                          type="number"
                          min={0}
                          max={field.max}
                          value={quotaForm[field.key] ?? ''}
                          onChange={(e) =>
                            setQuotaForm((prev) => ({ ...prev, [field.key]: e.target.value }))
                          }
                          className="w-full px-3 py-2 rounded-xl border border-border-subtle bg-surface-2/50 text-sm text-ink-900 tabular-nums focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
                        />
                      </label>
                    ))}
                  </div>

                  <div className="flex justify-end pt-1">
                    <button
                      type="submit"
                      disabled={savingQuotas}
                      className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold disabled:opacity-50 transition-colors"
                    >
                      <Save className="w-3.5 h-3.5" />
                      {savingQuotas ? 'Saving...' : 'Save Quota Limits'}
                    </button>
                  </div>
                </form>
              </>
            ) : null}
          </div>
        </div>
      )}

      <ConfirmDialog
        isOpen={Boolean(confirmTarget)}
        onCancel={() => setConfirmTarget(null)}
        onConfirm={handleConfirmStatusChange}
        loading={updatingStatus}
        variant={confirmTarget?.is_active ? 'danger' : 'primary'}
        title={confirmTarget?.is_active ? 'Suspend Account' : 'Reactivate Account'}
        message={
          confirmTarget?.is_active
            ? `Are you sure you want to suspend ${confirmTarget.email}? They will immediately lose API and session access.`
            : `Reactivate ${confirmTarget?.email} so they can sign in and resume normal usage?`
        }
        confirmLabel={confirmTarget?.is_active ? 'Suspend Account' : 'Reactivate'}
      />
    </div>
  )
}
