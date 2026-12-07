import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import api from '../api'
import { getCampaignPreflight } from '../api/campaigns'
import { errorText, onboardingAPI } from '../api/onboarding'
import Button from '../components/ui/Button'
import Input from '../components/ui/Input'
import { Alert, AlertDescription } from '../components/ui/Alert'

const STAGES = [
  ['configuration', 'Campaign'],
  ['discovery', 'Prospects'],
  ['research', 'Research'],
  ['emails', 'Emails'],
  ['review', 'Review'],
]

const idempotencyKey = () => {
  const existing = sessionStorage.getItem('prosario_guided_key')
  if (existing) return existing
  const created = (typeof crypto !== 'undefined' && crypto.randomUUID) ? crypto.randomUUID() : `guided-${Date.now()}`
  sessionStorage.setItem('prosario_guided_key', created)
  return created
}

export default function GuidedCampaign() {
  const { guidedId } = useParams()
  const navigate = useNavigate()
  const [guided, setGuided] = useState(null)
  const [form, setForm] = useState({ name: '', offering: '', objective: '', target_audience: '', requested_lead_quantity: 25 })
  const [leads, setLeads] = useState([])
  const [explanations, setExplanations] = useState({})
  const [job, setJob] = useState(null)
  const [research, setResearch] = useState({})
  const [draftEmail, setDraftEmail] = useState(null)
  const [preflight, setPreflight] = useState(null)
  const [confirm, setConfirm] = useState(false)
  const [ack, setAck] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let ignore = false
    const load = async () => {
      try {
        const profile = await onboardingAPI.profile().catch(() => ({ data: {} }))
        if (guidedId) {
          const { data } = await onboardingAPI.guided(guidedId)
          if (!ignore) {
            setGuided(data)
            setForm({
              name: data.campaign_name,
              offering: data.payload?.offering || '',
              objective: data.payload?.objective || '',
              target_audience: data.payload?.target_audience || '',
              requested_lead_quantity: data.payload?.requested_lead_quantity || 25,
            })
            if (data.payload?.discovery_job_id) {
              api.get(`/api/lead-discovery/${data.payload.discovery_job_id}`)
                .then((response) => { if (!ignore) setJob(response.data) })
                .catch(() => {})
            }
          }
        } else if (!ignore) {
          const data = profile.data || {}
          setForm({
            name: data.company_name ? `${data.company_name} first campaign` : 'My first campaign',
            offering: data.value_proposition || data.business_description || '',
            objective: (data.outreach_goals || [])[0] || '',
            target_audience: data.ideal_customer_description || '',
            requested_lead_quantity: 25,
          })
        }
      } catch (err) {
        if (!ignore) setError(errorText(err, 'Could not load the guided campaign.'))
      }
    }
    load()
    return () => { ignore = true }
  }, [guidedId])

  const stage = guided?.stage || 'configuration'
  const stageIndex = Math.max(0, STAGES.findIndex(([id]) => id === stage))

  const saveStage = async (nextStage, extra = {}) => {
    if (!guided) return null
    const { data } = await onboardingAPI.updateGuided(guided.id, {
      name: form.name,
      stage: nextStage,
      payload: { ...form, ...extra },
    })
    setGuided(data)
    return data
  }

  const createDraft = async (event) => {
    event.preventDefault()
    if (!form.name.trim()) {
      setError('Campaign name is required.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const { data } = await onboardingAPI.createGuided(form, idempotencyKey())
      sessionStorage.removeItem('prosario_guided_key')
      navigate(`/campaigns/guided/${data.id}`, { replace: true })
    } catch (err) {
      setError(errorText(err, 'Could not save the campaign draft.'))
    } finally {
      setBusy(false)
    }
  }

  const loadLeads = async () => {
    try {
      const response = await api.get('/leads', { params: { page: 1, page_size: 20 } })
      const rows = response.data.leads || []
      setLeads(rows)
      const reasons = {}
      await Promise.all(rows.slice(0, 8).map(async (lead) => {
        try {
          const { data } = await onboardingAPI.whyLead(lead.id)
          reasons[lead.id] = data.explanation
        } catch {
          reasons[lead.id] = 'Relevance could not be checked for this prospect.'
        }
      }))
      setExplanations(reasons)
    } catch (err) {
      setError(errorText(err, 'Saved prospects could not be loaded.'))
    }
  }

  const startDiscovery = async () => {
    setBusy(true)
    setError('')
    try {
      const audience = [form.target_audience, form.offering].filter(Boolean).join(' ').trim()
      if (!audience) {
        setError('Add a target audience or offering before discovery. That keeps the search tied to your business.')
        setBusy(false)
        return
      }
      const quantity = Math.min(Number(form.requested_lead_quantity) || 25, 100)
      const { data } = await api.post('/api/lead-discovery/start', {
        keywords: audience.slice(0, 500),
        location: guided?.payload?.target_locations?.[0] || undefined,
        industry: guided?.payload?.target_industries?.[0] || undefined,
        job_title: guided?.payload?.target_job_titles?.[0] || undefined,
        company_size: guided?.payload?.target_company_sizes?.[0] || undefined,
        max_results: quantity,
        limit: quantity,
      })
      setJob(data)
      await saveStage('discovery', { discovery_job_id: data.id })
    } catch (err) {
      setError(errorText(err, 'Discovery could not be started.'))
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    if (!job?.id) return undefined
    let cancelled = false
    if (['completed', 'failed', 'cancelled'].includes(job.status)) {
      loadLeads()
      return undefined
    }
    const timer = setInterval(async () => {
      try {
        const { data } = await api.get(`/api/lead-discovery/${job.id}`)
        if (!cancelled) setJob(data)
      } catch (err) {
        if (!cancelled) setError(errorText(err, 'Discovery progress could not be refreshed.'))
      }
    }, 4000)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [job?.id, job?.status])

  const researchLead = async (lead) => {
    setBusy(true)
    setError('')
    try {
      const { data } = await onboardingAPI.researchLead(lead.id)
      setResearch((current) => ({ ...current, [lead.id]: data }))
    } catch (err) {
      setError(errorText(err, 'Research could not be completed.'))
    } finally {
      setBusy(false)
    }
  }

  const generateEmail = async (lead) => {
    setBusy(true)
    setError('')
    try {
      const response = await api.post('/api/generate-email', {
        lead_id: lead.id,
        tone: 'professional',
        goal: form.objective || 'start a relevant conversation',
        product_description: form.offering || undefined,
      })
      setDraftEmail({ ...response.data, lead })
    } catch (err) {
      setError(errorText(err, 'Email generation failed. You can write the sequence in the campaign editor.'))
    } finally {
      setBusy(false)
    }
  }

  const loadPreflight = async () => {
    if (!guided) return
    setBusy(true)
    setError('')
    try {
      setPreflight(await getCampaignPreflight(guided.campaign_id))
      await saveStage('review')
    } catch (err) {
      setError(errorText(err, 'Readiness could not be checked.'))
    } finally {
      setBusy(false)
    }
  }

  const launch = async () => {
    setBusy(true)
    setError('')
    try {
      await onboardingAPI.launchGuided(guided.id, { confirm, acknowledge_warnings: ack })
      navigate(`/campaigns/${guided.campaign_id}`)
    } catch (err) {
      const detail = err.response?.data?.detail
      setError(errorText(err, 'Launch was blocked.'))
      if (detail?.preflight) setPreflight(detail.preflight)
    } finally {
      setBusy(false)
    }
  }

  const findings = useMemo(() => preflight?.findings || [], [preflight])

  return (
    <div className="mx-auto max-w-4xl space-y-6 p-4 sm:p-8">
      <header>
        <p className="text-xs font-bold uppercase tracking-wider text-brand-600">Guided campaign</p>
        <h1 className="font-display text-3xl font-extrabold text-ink-900">Prepare your first campaign</h1>
        <p className="mt-2 text-sm text-ink-600">This uses the same campaign records as the rest of Prosario. Nothing is sent until you confirm launch and readiness checks pass.</p>
      </header>
      <ol className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {STAGES.map(([id, label], index) => (
          <li key={id} className={`rounded-xl px-3 py-2 text-xs font-semibold ${index <= stageIndex ? 'bg-brand-500 text-white' : 'bg-surface text-ink-500'}`} aria-current={id === stage ? 'step' : undefined}>
            {index + 1}. {label}
          </li>
        ))}
      </ol>
      {error && <Alert variant="destructive"><AlertDescription>{typeof error === 'string' ? error : 'Something went wrong.'}</AlertDescription></Alert>}

      {!guided && (
        <form onSubmit={createDraft} className="glass-card space-y-4 rounded-3xl border border-border-subtle p-5">
          <Input label="Campaign name" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} required />
          <label className="block text-xs font-medium text-ink-600">Business offering
            <textarea className="mt-1.5 min-h-20 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm" value={form.offering} onChange={(event) => setForm({ ...form, offering: event.target.value })} />
          </label>
          <Input label="Campaign objective" value={form.objective} onChange={(event) => setForm({ ...form, objective: event.target.value })} />
          <label className="block text-xs font-medium text-ink-600">Target audience
            <textarea className="mt-1.5 min-h-20 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm" value={form.target_audience} onChange={(event) => setForm({ ...form, target_audience: event.target.value })} />
          </label>
          <Input label="Requested lead quantity" type="number" min="1" max="100" value={form.requested_lead_quantity} onChange={(event) => setForm({ ...form, requested_lead_quantity: Number(event.target.value) })} />
          <p className="text-xs text-ink-500">Suggestions come from your business profile. Change anything before saving. Saving creates a draft and does not spend discovery credits.</p>
          <Button type="submit" loading={busy}>Save draft</Button>
        </form>
      )}

      {guided && (
        <div className="space-y-4">
          <section className="glass-card rounded-3xl border border-border-subtle p-5">
            <h2 className="font-bold text-ink-900">Discover prospects</h2>
            <p className="mt-1 text-sm text-ink-600">Starting discovery uses your configured providers and may consume credits. Results are saved only when you keep them. Prosario will not invent prospects to fill the requested quantity.</p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button type="button" onClick={startDiscovery} loading={busy}>Start discovery</Button>
              <Button type="button" variant="secondary" onClick={loadLeads}>Refresh saved prospects</Button>
              <Link to="/discover-leads" className="inline-flex items-center text-sm font-semibold text-brand-600">Open discovery</Link>
            </div>
            {job && (
              <p className="mt-3 text-sm text-ink-700" role="status">
                Status: {job.status}. Found {job.domains_found ?? 0}. Crawled {job.domains_crawled ?? 0}. Leads created {job.leads_created ?? 0}.
                {job.error_message ? ` ${job.error_message}` : ''}
              </p>
            )}
          </section>

          <section className="glass-card rounded-3xl border border-border-subtle p-5">
            <h2 className="font-bold text-ink-900">Saved prospects</h2>
            {leads.length === 0 && <p className="mt-2 text-sm text-ink-500">No saved prospects yet. Discovery results appear here after you save them.</p>}
            <div className="mt-3 space-y-3">
              {leads.map((lead) => (
                <article key={lead.id} className="rounded-2xl border border-border-subtle p-3">
                  <h3 className="text-sm font-bold text-ink-900">{lead.full_name || `${lead.first_name} ${lead.last_name}`}</h3>
                  <p className="text-xs text-ink-500">{lead.title || lead.job_title || 'Title unavailable'} · {lead.company || 'Company unavailable'} · {lead.email}</p>
                  <p className="mt-2 text-sm text-ink-700">{explanations[lead.id] || 'Choose refresh to load a relevance explanation from saved prospect fields.'}</p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <Button type="button" size="sm" variant="secondary" onClick={() => researchLead(lead)} disabled={busy}>Research</Button>
                    <Button type="button" size="sm" variant="secondary" onClick={() => generateEmail(lead)} disabled={busy}>Generate draft</Button>
                  </div>
                  {research[lead.id] && (
                    <pre className="mt-2 whitespace-pre-wrap text-xs text-ink-700">{research[lead.id].research_notes || `Research status: ${research[lead.id].research_status}`}</pre>
                  )}
                </article>
              ))}
            </div>
          </section>

          {draftEmail && (
            <section className="glass-card rounded-3xl border border-border-subtle p-5">
              <h2 className="font-bold text-ink-900">Review generated draft</h2>
              <p className="text-xs text-ink-500">This draft is not sent. Edit it here, then copy it into the campaign sequence before launch.</p>
              <Input className="mt-3" label="Subject" value={draftEmail.subject} onChange={(event) => setDraftEmail({ ...draftEmail, subject: event.target.value })} />
              <label className="mt-3 block text-xs font-medium text-ink-600">Body
                <textarea className="mt-1.5 min-h-40 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm" value={draftEmail.body} onChange={(event) => setDraftEmail({ ...draftEmail, body: event.target.value })} />
              </label>
              <Link className="mt-3 inline-flex text-sm font-semibold text-brand-600" to={`/campaigns/${guided.campaign_id}`}>Open campaign editor</Link>
            </section>
          )}

          <section className="glass-card rounded-3xl border border-border-subtle p-5">
            <h2 className="font-bold text-ink-900">Review and launch</h2>
            <Button type="button" variant="secondary" onClick={loadPreflight} loading={busy}>Check readiness</Button>
            {preflight && (
              <div className="mt-3 space-y-2">
                <p className="text-sm font-semibold text-ink-800">{preflight.ready ? 'No critical issues.' : `${preflight.blocker_count} critical issue(s).`}</p>
                <p className="text-xs text-ink-500">These checks do not guarantee inbox placement.</p>
                {findings.map((finding) => (
                  <article key={`${finding.check}-${finding.title}`} className="rounded-xl border border-border-subtle p-3 text-sm">
                    <p className="font-semibold text-ink-900">{finding.title}</p>
                    <p className="text-ink-600">{finding.message}</p>
                    {finding.action_path && <Link className="text-xs font-semibold text-brand-600" to={finding.action_path}>{finding.action_label || 'Fix'}</Link>}
                  </article>
                ))}
              </div>
            )}
            <label className="mt-4 flex items-center gap-2 text-sm text-ink-800">
              <input type="checkbox" checked={ack} onChange={(event) => setAck(event.target.checked)} />
              I have reviewed the warnings.
            </label>
            <label className="mt-2 flex items-center gap-2 text-sm text-ink-800">
              <input type="checkbox" checked={confirm} onChange={(event) => setConfirm(event.target.checked)} />
              I explicitly approve launching this campaign.
            </label>
            <Button className="mt-4" type="button" onClick={launch} loading={busy} disabled={!confirm}>Launch campaign</Button>
          </section>
        </div>
      )}
    </div>
  )
}
