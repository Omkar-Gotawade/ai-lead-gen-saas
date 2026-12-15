import { useEffect, useState } from 'react'
import { CheckCircle2, FileUp, Loader2, Search, Users, XCircle } from 'lucide-react'
import api, { leadsAPI } from '../../api'
import { errorText } from '../../api/onboarding'
import Button from '../ui/Button'
import Input from '../ui/Input'

export default function StudioSourcingStep({
  form,
  guided,
  job,
  jobProgress,
  onStartDiscovery,
  onCancelDiscovery,
  selectedLeadIds,
  onToggleLeadId,
  onAddLeadIds,
  onLeadsUpdated,
  busy,
  onNext,
  onBack,
}) {
  const [sourceTab, setSourceTab] = useState('discover')
  const [discoveredCards, setDiscoveredCards] = useState([])
  const [selectedCardIds, setSelectedCardIds] = useState([])
  const [importingCards, setImportingCards] = useState(false)
  const [importSummary, setImportSummary] = useState(null)

  const [csvFile, setCsvFile] = useState(null)
  const [csvUploading, setCsvUploading] = useState(false)
  const [csvResult, setCsvResult] = useState(null)

  const [existingLeads, setExistingLeads] = useState([])
  const [existingPage, setExistingPage] = useState(1)
  const [existingTotal, setExistingTotal] = useState(0)
  const [search, setSearch] = useState('')
  const [industryFilter, setIndustryFilter] = useState(form.target_industries?.[0] || '')
  const [locationFilter, setLocationFilter] = useState(form.target_locations?.[0] || '')
  const [eligibilityFilter, setEligibilityFilter] = useState('')
  const [loadingExisting, setLoadingExisting] = useState(false)
  const [stepError, setStepError] = useState('')

  const loadDiscoveredCards = async (jobId) => {
    if (!jobId) return
    try {
      const res = await api.get(`/api/lead-discovery/${jobId}/companies`, { params: { limit: 100 } })
      const cards = Array.isArray(res.data) ? res.data : []
      setDiscoveredCards(cards)
      setSelectedCardIds(cards.filter((c) => Boolean(c.best_email)).map((c) => c.id))
    } catch {
      // Non-fatal while job is initializing
    }
  }

  useEffect(() => {
    if (job?.id && ['running', 'completed'].includes(job.status)) {
      loadDiscoveredCards(job.id)
    }
  }, [job?.id, job?.status])

  const loadExistingLeads = async (page = 1) => {
    setLoadingExisting(true)
    setStepError('')
    try {
      const params = {
        page,
        page_size: 20,
        ...(search.trim() && { search: search.trim() }),
        ...(industryFilter.trim() && { industry: industryFilter.trim() }),
        ...(locationFilter.trim() && { location: locationFilter.trim() }),
        ...(eligibilityFilter && { send_eligibility: eligibilityFilter }),
      }
      const res = await api.get('/leads', { params })
      setExistingLeads(res.data?.leads || [])
      setExistingTotal(res.data?.total || 0)
      setExistingPage(res.data?.page || page)
    } catch (err) {
      setStepError(errorText(err, 'Could not load existing leads.'))
    } finally {
      setLoadingExisting(false)
    }
  }

  useEffect(() => {
    if (sourceTab === 'existing') {
      loadExistingLeads(1)
    }
  }, [sourceTab])

  const handleBulkImportCards = async () => {
    if (!job?.id || selectedCardIds.length === 0) return
    setImportingCards(true)
    setStepError('')
    try {
      const res = await api.post(`/api/lead-discovery/${job.id}/bulk-import`, {
        discovered_domain_ids: selectedCardIds,
      })
      setImportSummary(res.data)
      if (Array.isArray(res.data?.lead_ids) && res.data.lead_ids.length > 0) {
        onAddLeadIds(res.data.lead_ids)
      }
      await onLeadsUpdated?.()
    } catch (err) {
      setStepError(errorText(err, 'Failed to import discovered leads.'))
    } finally {
      setImportingCards(false)
    }
  }

  const handleCsvUpload = async (event) => {
    event.preventDefault()
    if (!csvFile) {
      setStepError('Choose a CSV file first.')
      return
    }
    setCsvUploading(true)
    setStepError('')
    try {
      const res = await leadsAPI.uploadCSV(csvFile)
      setCsvResult(res.data)
      await onLeadsUpdated?.()
    } catch (err) {
      setStepError(errorText(err, 'CSV upload failed.'))
    } finally {
      setCsvUploading(false)
    }
  }

  const toggleCard = (id) => {
    setSelectedCardIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    )
  }

  return (
    <section className="glass-card rounded-3xl border border-border-subtle p-6 space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-display font-bold text-ink-900">Step 2: Source Leads</h2>
          <p className="text-xs text-ink-500 mt-0.5">
            Discover new prospects, upload a CSV, or select existing leads. Selected leads: <strong>{selectedLeadIds.length}</strong>
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {[
            ['discover', 'Discover New', Search],
            ['csv', 'Upload CSV', FileUp],
            ['existing', 'Existing Leads', Users],
          ].map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              onClick={() => setSourceTab(id)}
              className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-bold transition-all ${
                sourceTab === id
                  ? 'bg-brand-500 text-white shadow-sm'
                  : 'bg-surface-1 text-ink-600 border border-border-subtle hover:bg-surface-2'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {label}
            </button>
          ))}
        </div>
      </div>

      {stepError && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700 font-medium">
          {stepError}
        </div>
      )}

      {sourceTab === 'discover' && (
        <div className="space-y-4">
          <div className="rounded-2xl bg-surface-1 border border-border-subtle p-4 space-y-3">
            <p className="text-xs text-ink-600">
              Discovery uses your configured providers and target audience (<strong>{form.target_audience || form.offering || 'Not set'}</strong>).
            </p>
            <div className="flex flex-wrap gap-2">
              <Button type="button" onClick={onStartDiscovery} loading={busy}>
                {job && !['completed', 'failed', 'cancelled'].includes(job.status) ? 'Discovery Running...' : 'Start Lead Discovery'}
              </Button>
              {job && !['completed', 'failed', 'cancelled'].includes(job.status) && (
                <Button type="button" variant="secondary" onClick={onCancelDiscovery}>
                  <XCircle className="w-3.5 h-3.5 mr-1" /> Cancel Job
                </Button>
              )}
            </div>
            {job && (
              <div className="text-xs text-ink-700 flex items-center gap-2 pt-1" role="status">
                {!['completed', 'failed', 'cancelled'].includes(job.status) && (
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-brand-600" />
                )}
                <span>
                  Status: <strong className="uppercase">{job.status}</strong>
                  {typeof jobProgress === 'number' ? ` (${Math.round(jobProgress)}%)` : ''} · Found {job.domains_found ?? 0} · Crawled {job.domains_crawled ?? 0} · Leads created {job.leads_created ?? 0}
                  {job.error_message ? ` — ${job.error_message}` : ''}
                </span>
              </div>
            )}
          </div>

          {discoveredCards.length > 0 && (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-ink-700">
                  Discovered Companies ({discoveredCards.length}) · {selectedCardIds.length} selected
                </span>
                <Button
                  type="button"
                  size="sm"
                  onClick={handleBulkImportCards}
                  loading={importingCards}
                  disabled={selectedCardIds.length === 0}
                >
                  Import Selected ({selectedCardIds.length})
                </Button>
              </div>
              {importSummary && (
                <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-4 py-2.5 text-xs text-emerald-800">
                  Imported <strong>{importSummary.imported}</strong> · Duplicates skipped: {importSummary.skipped_duplicate} · No email: {importSummary.skipped_no_email} · Rejected: {importSummary.skipped_rejected}
                </div>
              )}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 max-h-72 overflow-y-auto pr-1">
                {discoveredCards.map((card) => (
                  <label
                    key={card.id}
                    className="flex items-start gap-2.5 rounded-xl border border-border-subtle bg-surface-0 p-3 text-xs cursor-pointer hover:border-brand-400"
                  >
                    <input
                      type="checkbox"
                      checked={selectedCardIds.includes(card.id)}
                      onChange={() => toggleCard(card.id)}
                      className="mt-0.5"
                    />
                    <div className="min-w-0 flex-1">
                      <div className="font-bold text-ink-900 truncate">{card.company_name || card.domain}</div>
                      <div className="text-ink-500 truncate">{card.best_email || 'No email found'}</div>
                      <div className="text-[11px] text-ink-400 truncate">
                        {card.industry || 'Industry unknown'} · {card.location || 'Location unknown'}
                      </div>
                    </div>
                  </label>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {sourceTab === 'csv' && (
        <form onSubmit={handleCsvUpload} className="rounded-2xl bg-surface-1 border border-border-subtle p-5 space-y-4">
          <p className="text-xs text-ink-600">
            Upload a CSV with columns such as <code>email</code>, <code>first_name</code>, <code>last_name</code>, <code>company</code>, <code>title</code>, <code>industry</code>, <code>location</code>. Invalid or duplicate rows are skipped without losing valid records.
          </p>
          <input
            type="file"
            accept=".csv,text/csv"
            onChange={(e) => setCsvFile(e.target.files?.[0] || null)}
            className="block w-full text-xs text-ink-700 file:mr-3 file:rounded-lg file:border-0 file:bg-brand-500 file:px-3 file:py-2 file:text-xs file:font-bold file:text-white hover:file:bg-brand-600"
          />
          <Button type="submit" loading={csvUploading} disabled={!csvFile}>
            Upload &amp; Import CSV
          </Button>
          {csvResult && (
            <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-4 py-3 text-xs text-emerald-800 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>
                Added: <strong>{csvResult.added ?? 0}</strong> · Skipped: {csvResult.skipped ?? 0} · Duplicates: {csvResult.duplicates ?? 0}
              </span>
            </div>
          )}
        </form>
      )}

      {sourceTab === 'existing' && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-2.5">
            <Input
              placeholder="Search name, email, company..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <Input
              placeholder="Filter industry..."
              value={industryFilter}
              onChange={(e) => setIndustryFilter(e.target.value)}
            />
            <Input
              placeholder="Filter location..."
              value={locationFilter}
              onChange={(e) => setLocationFilter(e.target.value)}
            />
            <select
              value={eligibilityFilter}
              onChange={(e) => setEligibilityFilter(e.target.value)}
              aria-label="Filter by send eligibility"
              className="rounded-lg border border-border-subtle bg-surface-0 px-3 py-2 text-xs text-ink-800"
            >
              <option value="">All statuses</option>
              <option value="SENDABLE">SENDABLE</option>
              <option value="RISKY">RISKY</option>
              <option value="DO_NOT_SEND">DO_NOT_SEND</option>
              <option value="UNVERIFIED">UNVERIFIED</option>
            </select>
          </div>
          <div className="flex items-center justify-between">
            <Button type="button" size="sm" variant="secondary" onClick={() => loadExistingLeads(1)} loading={loadingExisting}>
              Apply Filters
            </Button>
            <span className="text-xs text-ink-500">Total matching: {existingTotal}</span>
          </div>

          <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
            {existingLeads.length === 0 && !loadingExisting && (
              <p className="text-xs text-ink-500 py-4 text-center">No matching leads found.</p>
            )}
            {existingLeads.map((lead) => (
              <label
                key={lead.id}
                className="flex items-center justify-between gap-3 rounded-xl border border-border-subtle bg-surface-0 p-3 text-xs cursor-pointer hover:border-brand-400"
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <input
                    type="checkbox"
                    checked={selectedLeadIds.includes(lead.id)}
                    onChange={() => onToggleLeadId(lead.id)}
                  />
                  <div className="min-w-0">
                    <div className="font-bold text-ink-900 truncate">
                      {lead.full_name || `${lead.first_name || ''} ${lead.last_name || ''}`.trim()} · {lead.email}
                    </div>
                    <div className="text-ink-500 truncate">
                      {lead.job_title || lead.title || 'Role unavailable'} at {lead.company || 'Company unavailable'}
                    </div>
                  </div>
                </div>
                <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-surface-2 text-ink-700 shrink-0">
                  {lead.send_eligibility || 'UNVERIFIED'}
                </span>
              </label>
            ))}
          </div>

          {existingTotal > 20 && (
            <div className="flex items-center justify-between pt-2">
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={existingPage <= 1 || loadingExisting}
                onClick={() => loadExistingLeads(existingPage - 1)}
              >
                Previous
              </Button>
              <span className="text-xs text-ink-500">Page {existingPage}</span>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={existingPage * 20 >= existingTotal || loadingExisting}
                onClick={() => loadExistingLeads(existingPage + 1)}
              >
                Next
              </Button>
            </div>
          )}
        </div>
      )}

      <div className="flex items-center justify-between pt-4 border-t border-border-subtle">
        <Button type="button" variant="secondary" onClick={onBack}>Back</Button>
        <Button type="button" onClick={onNext} disabled={!guided}>Continue to Qualification</Button>
      </div>
    </section>
  )
}
