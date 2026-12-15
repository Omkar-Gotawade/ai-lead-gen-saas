import { useMemo, useState } from 'react'
import { AlertTriangle, CheckCircle2, ShieldCheck, Sparkles } from 'lucide-react'
import api from '../../api'
import { enqueueLeadsToCampaign } from '../../api/campaigns'
import { errorText, onboardingAPI } from '../../api/onboarding'
import Button from '../ui/Button'

export default function StudioQualificationStep({
  guided,
  leads,
  enrolledLeads,
  explanations,
  research,
  selectedLeadIds,
  excludedLeadIds,
  onToggleLead,
  onResearchLead,
  onLeadsRefreshed,
  busy,
  onNext,
  onBack,
}) {
  const [verifying, setVerifying] = useState(false)
  const [enrolling, setEnrolling] = useState(false)
  const [statusMessage, setStatusMessage] = useState('')
  const [stepError, setStepError] = useState('')

  const enrolledIds = useMemo(
    () => new Set((enrolledLeads || []).map((item) => item.lead_id)),
    [enrolledLeads]
  )

  // Deduplicate by normalized email so duplicate records are visible and not double-enrolled
  const { uniqueLeads, duplicateEmails } = useMemo(() => {
    const seen = new Map()
    const dupes = new Set()
    const list = []
    for (const lead of leads) {
      const emailKey = (lead.email || '').trim().toLowerCase()
      if (emailKey && seen.has(emailKey)) {
        dupes.add(emailKey)
        continue
      }
      if (emailKey) seen.set(emailKey, lead.id)
      list.push(lead)
    }
    return { uniqueLeads: list, duplicateEmails: Array.from(dupes) }
  }, [leads])

  const counts = useMemo(() => {
    let selected = 0
    let rejected = 0
    let unverified = 0
    let dncOrUnsub = 0
    for (const lead of uniqueLeads) {
      const blocked = Boolean(lead.do_not_contact || lead.is_do_not_contact || lead.unsubscribed_at)
      if (blocked) {
        dncOrUnsub += 1
        rejected += 1
        continue
      }
      if (excludedLeadIds.includes(lead.id)) {
        rejected += 1
        continue
      }
      if (selectedLeadIds.includes(lead.id) || enrolledIds.has(lead.id)) {
        selected += 1
      }
      if (lead.send_eligibility !== 'SENDABLE') {
        unverified += 1
      }
    }
    return { selected, rejected, pending: Math.max(0, uniqueLeads.length - selected - rejected), unverified, dncOrUnsub }
  }, [uniqueLeads, selectedLeadIds, excludedLeadIds, enrolledIds])

  const eligibleSelectedIds = useMemo(() => {
    return uniqueLeads
      .filter((lead) => {
        if (!selectedLeadIds.includes(lead.id)) return false
        if (excludedLeadIds.includes(lead.id)) return false
        if (lead.do_not_contact || lead.is_do_not_contact || lead.unsubscribed_at) return false
        return lead.send_eligibility === 'SENDABLE'
      })
      .map((lead) => lead.id)
  }, [uniqueLeads, selectedLeadIds, excludedLeadIds])

  const handleBulkVerify = async () => {
    const toVerify = uniqueLeads
      .filter((l) => selectedLeadIds.includes(l.id) && !l.do_not_contact && !l.is_do_not_contact && !l.unsubscribed_at)
      .map((l) => l.id)
    if (toVerify.length === 0) {
      setStepError('Select at least one non-DNC lead to verify.')
      return
    }
    setVerifying(true)
    setStepError('')
    setStatusMessage('')
    try {
      await api.post('/api/leads/bulk-verify', { lead_ids: toVerify })
      setStatusMessage(`Verification queued for ${toVerify.length} lead(s). Refreshing status...`)
      await new Promise((resolve) => setTimeout(resolve, 1500))
      await onLeadsRefreshed?.()
    } catch (err) {
      setStepError(errorText(err, 'Bulk verification failed.'))
    } finally {
      setVerifying(false)
    }
  }

  const handleEnrollSelected = async () => {
    if (!guided?.campaign_id) return
    if (eligibleSelectedIds.length === 0) {
      setStepError('No SENDABLE (non-DNC, non-unsubscribed) selected leads to enroll. Verify selected emails first.')
      return
    }
    setEnrolling(true)
    setStepError('')
    setStatusMessage('')
    try {
      const res = await enqueueLeadsToCampaign(guided.campaign_id, eligibleSelectedIds)
      setStatusMessage(
        `Enrolled ${res.enqueued_count ?? 0} lead(s) (${res.skipped_count ?? 0} already enrolled). No emails sent.`
      )
      await onLeadsRefreshed?.()
    } catch (err) {
      setStepError(errorText(err, 'Failed to enroll selected leads.'))
    } finally {
      setEnrolling(false)
    }
  }

  return (
    <section className="glass-card rounded-3xl border border-border-subtle p-6 space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-display font-bold text-ink-900">Step 3: Qualify &amp; Enroll Leads</h2>
          <p className="text-xs text-ink-500 mt-0.5">
            Review qualification reasons, verify email deliverability, exclude DNC/unsubscribed contacts, and enroll sendable leads.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" variant="secondary" onClick={handleBulkVerify} loading={verifying}>
            <ShieldCheck className="w-3.5 h-3.5 mr-1" /> Verify Selected
          </Button>
          <Button type="button" size="sm" onClick={handleEnrollSelected} loading={enrolling} disabled={eligibleSelectedIds.length === 0}>
            Enroll Sendable ({eligibleSelectedIds.length})
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
        <div className="rounded-xl bg-surface-1 border border-border-subtle p-3">
          <div className="text-ink-400 font-bold uppercase">Selected</div>
          <div className="text-xl font-display font-extrabold text-brand-600 mt-0.5">{counts.selected}</div>
        </div>
        <div className="rounded-xl bg-surface-1 border border-border-subtle p-3">
          <div className="text-ink-400 font-bold uppercase">Rejected / DNC</div>
          <div className="text-xl font-display font-extrabold text-ink-900 mt-0.5">{counts.rejected}</div>
        </div>
        <div className="rounded-xl bg-surface-1 border border-border-subtle p-3">
          <div className="text-ink-400 font-bold uppercase">Pending</div>
          <div className="text-xl font-display font-extrabold text-ink-900 mt-0.5">{counts.pending}</div>
        </div>
        <div className="rounded-xl bg-surface-1 border border-border-subtle p-3">
          <div className="text-ink-400 font-bold uppercase">Unverified</div>
          <div className="text-xl font-display font-extrabold text-amber-600 mt-0.5">{counts.unverified}</div>
        </div>
      </div>

      {duplicateEmails.length > 0 && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>Deduplicated {duplicateEmails.length} duplicate email address(es) from review.</span>
        </div>
      )}

      {statusMessage && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{statusMessage}</span>
        </div>
      )}

      {stepError && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-700 font-medium">
          {stepError}
        </div>
      )}

      <div className="space-y-2.5 max-h-96 overflow-y-auto pr-1">
        {uniqueLeads.length === 0 && (
          <p className="text-xs text-ink-500 py-6 text-center">No leads loaded yet. Go back to Step 2 to discover, upload, or select leads.</p>
        )}
        {uniqueLeads.map((lead) => {
          const isDnc = Boolean(lead.do_not_contact || lead.is_do_not_contact || lead.unsubscribed_at)
          const isEnrolled = enrolledIds.has(lead.id)
          const isSelected = selectedLeadIds.includes(lead.id) && !excludedLeadIds.includes(lead.id) && !isDnc
          return (
            <div key={lead.id} className="rounded-2xl border border-border-subtle bg-surface-0 p-3.5 text-xs space-y-2">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <label className="flex items-start gap-2.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={isSelected || isEnrolled}
                    disabled={isDnc || isEnrolled}
                    onChange={() => onToggleLead(lead.id)}
                    className="mt-0.5"
                  />
                  <div>
                    <div className="font-bold text-ink-900">
                      {lead.full_name || `${lead.first_name || ''} ${lead.last_name || ''}`.trim()} · {lead.email}
                    </div>
                    <div className="text-ink-500">
                      {lead.job_title || lead.title || 'Role unavailable'} · {lead.company || 'Company unavailable'} · {lead.industry || 'Industry unavailable'} · {lead.location || 'Location unavailable'}
                    </div>
                  </div>
                </label>
                <div className="flex items-center gap-1.5 flex-wrap">
                  {isDnc && (
                    <span className="px-2 py-0.5 rounded-full bg-red-100 text-red-700 font-bold text-[10px]">
                      DNC / Unsubscribed
                    </span>
                  )}
                  <span className={`px-2 py-0.5 rounded-full font-bold text-[10px] ${
                    lead.send_eligibility === 'SENDABLE' ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-700'
                  }`}>
                    {lead.send_eligibility || 'UNVERIFIED'}
                  </span>
                  {isEnrolled && (
                    <span className="px-2 py-0.5 rounded-full bg-brand-50 text-brand-700 font-bold text-[10px]">
                      Enrolled
                    </span>
                  )}
                </div>
              </div>
              <p className="text-ink-600">{explanations[lead.id] || 'Relevance explanation pending.'}</p>
              <div className="flex items-center gap-2">
                <Button type="button" size="sm" variant="secondary" onClick={() => onResearchLead(lead)} disabled={busy}>
                  <Sparkles className="w-3 h-3 mr-1" /> Research
                </Button>
                {research[lead.id] && (
                  <span className="text-[11px] text-ink-500 truncate">
                    {research[lead.id].research_notes ? 'Research saved.' : `Status: ${research[lead.id].research_status}`}
                  </span>
                )}
              </div>
            </div>
          )
        })}
      </div>

      <div className="flex items-center justify-between pt-4 border-t border-border-subtle">
        <Button type="button" variant="secondary" onClick={onBack}>Back</Button>
        <Button type="button" onClick={onNext}>Continue to Email &amp; Sequence</Button>
      </div>
    </section>
  )
}
