import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AlertTriangle, CheckCircle2, ShieldAlert, Sparkles } from 'lucide-react'
import api from '../api'
import { getCampaignLeads } from '../api/campaigns'
import { getSequenceSteps } from '../api/sequenceSteps'
import { errorText, onboardingAPI } from '../api/onboarding'
import Button from '../components/ui/Button'
import Input from '../components/ui/Input'
import { Alert, AlertDescription } from '../components/ui/Alert'
import CampaignPreflightPanel from '../components/CampaignPreflightPanel'
import StudioSourcingStep from '../components/studio/StudioSourcingStep'
import StudioQualificationStep from '../components/studio/StudioQualificationStep'
import StudioSequenceStep from '../components/studio/StudioSequenceStep'

const STUDIO_STEPS = [
  { num: 1, backendStage: 'configuration', label: 'Objective' },
  { num: 2, backendStage: 'discovery', label: 'Lead Sourcing' },
  { num: 3, backendStage: 'research', label: 'Qualification' },
  { num: 4, backendStage: 'emails', label: 'Email & Sequence' },
  { num: 5, backendStage: 'review', label: 'Preflight' },
  { num: 6, backendStage: 'review', label: 'Launch' },
]

const STAGE_TO_DEFAULT_STEP = {
  configuration: 1,
  discovery: 2,
  research: 3,
  emails: 4,
  review: 5,
  launched: 6,
}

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
  const [activeStep, setActiveStep] = useState(1)
  const [form, setForm] = useState({
    name: '',
    offering: '',
    objective: '',
    target_audience: '',
    ideal_customer_profile: '',
    target_industries: [],
    target_locations: [],
    requested_lead_quantity: 25,
  })
  const [industryInput, setIndustryInput] = useState('')
  const [locationInput, setLocationInput] = useState('')

  const [leads, setLeads] = useState([])
  const [enrolledLeads, setEnrolledLeads] = useState([])
  const [sequenceSteps, setSequenceSteps] = useState([])
  const [explanations, setExplanations] = useState({})
  const [selectedLeadIds, setSelectedLeadIds] = useState([])
  const [excludedLeadIds, setExcludedLeadIds] = useState([])

  const [job, setJob] = useState(null)
  const [jobProgress, setJobProgress] = useState(null)
  const [research, setResearch] = useState({})
  const [preflight, setPreflight] = useState(null)
  const [confirm, setConfirm] = useState(false)
  const [ack, setAck] = useState(false)
  const [suggestingIcp, setSuggestingIcp] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const loadCampaignAssets = useCallback(async (campaignId) => {
    if (!campaignId) return
    const [stepsRes, enrolledRes] = await Promise.all([
      getSequenceSteps(campaignId).catch(() => []),
      getCampaignLeads(campaignId).catch(() => []),
    ])
    setSequenceSteps(Array.isArray(stepsRes) ? stepsRes : [])
    setEnrolledLeads(Array.isArray(enrolledRes) ? enrolledRes : [])
  }, [])

  const loadLeads = useCallback(async () => {
    try {
      const response = await api.get('/leads', { params: { page: 1, page_size: 50 } })
      const rows = response.data?.leads || []
      setLeads(rows)
      const reasons = {}
      await Promise.all(rows.slice(0, 12).map(async (lead) => {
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
  }, [])

  useEffect(() => {
    let ignore = false
    const load = async () => {
      try {
        const profile = await onboardingAPI.profile().catch(() => ({ data: {} }))
        if (guidedId) {
          const { data } = await onboardingAPI.guided(guidedId)
          if (ignore) return
          setGuided(data)
          const p = data.payload || {}
          setForm({
            name: data.campaign_name || '',
            offering: p.offering || '',
            objective: p.objective || '',
            target_audience: p.target_audience || '',
            ideal_customer_profile: p.ideal_customer_profile || '',
            target_industries: p.target_industries || [],
            target_locations: p.target_locations || [],
            requested_lead_quantity: p.requested_lead_quantity || 25,
          })
          setIndustryInput((p.target_industries || []).join(', '))
          setLocationInput((p.target_locations || []).join(', '))
          setSelectedLeadIds(Array.isArray(p.selected_lead_ids) ? p.selected_lead_ids : [])
          setExcludedLeadIds(Array.isArray(p.excluded_lead_ids) ? p.excluded_lead_ids : [])
          setActiveStep(p.studio_step || STAGE_TO_DEFAULT_STEP[data.stage] || 2)

          await Promise.all([
            loadCampaignAssets(data.campaign_id),
            loadLeads(),
          ])

          if (p.discovery_job_id) {
            api.get(`/api/lead-discovery/${p.discovery_job_id}`)
              .then((response) => {
                if (!ignore) {
                  setJob(response.data?.job || response.data)
                  if (typeof response.data?.progress_percent === 'number') {
                    setJobProgress(response.data.progress_percent)
                  }
                }
              })
              .catch(() => {})
          }
        } else if (!ignore) {
          const data = profile.data || {}
          const industries = data.target_industries || []
          const locations = data.target_locations || []
          setForm({
            name: data.company_name ? `${data.company_name} first campaign` : 'My first campaign',
            offering: data.value_proposition || data.business_description || '',
            objective: (data.outreach_goals || [])[0] || '',
            target_audience: data.ideal_customer_description || '',
            ideal_customer_profile: data.ideal_customer_description || '',
            target_industries: industries,
            target_locations: locations,
            requested_lead_quantity: 25,
          })
          setIndustryInput(industries.join(', '))
          setLocationInput(locations.join(', '))
        }
      } catch (err) {
        if (!ignore) setError(errorText(err, 'Could not load the guided campaign.'))
      }
    }
    load()
    return () => { ignore = true }
  }, [guidedId, loadCampaignAssets, loadLeads])

  const persistProgress = async (nextStepNum, extraPayload = {}) => {
    const stepMeta = STUDIO_STEPS.find((s) => s.num === nextStepNum) || STUDIO_STEPS[0]
    if (!guided) return null
    const industries = industryInput.split(',').map((s) => s.trim()).filter(Boolean)
    const locations = locationInput.split(',').map((s) => s.trim()).filter(Boolean)
    const nextForm = {
      ...form,
      target_industries: industries,
      target_locations: locations,
    }
    setForm(nextForm)
    const { data } = await onboardingAPI.updateGuided(guided.id, {
      name: nextForm.name,
      stage: stepMeta.backendStage,
      payload: {
        ...nextForm,
        selected_lead_ids: selectedLeadIds,
        excluded_lead_ids: excludedLeadIds,
        studio_step: nextStepNum,
        ...extraPayload,
      },
    })
    setGuided(data)
    setActiveStep(nextStepNum)
    return data
  }

  const handleStep1Submit = async (event) => {
    event.preventDefault()
    if (!form.name.trim()) {
      setError('Campaign name is required.')
      return
    }
    const industries = industryInput.split(',').map((s) => s.trim()).filter(Boolean)
    const locations = locationInput.split(',').map((s) => s.trim()).filter(Boolean)
    const payload = {
      ...form,
      target_industries: industries,
      target_locations: locations,
    }
    setForm(payload)
    setBusy(true)
    setError('')
    try {
      if (!guided) {
        const { data } = await onboardingAPI.createGuided(payload, idempotencyKey())
        sessionStorage.removeItem('prosario_guided_key')
        navigate(`/campaigns/guided/${data.id}`, { replace: true })
      } else {
        await persistProgress(2, payload)
      }
    } catch (err) {
      setError(errorText(err, 'Could not save the campaign objective.'))
    } finally {
      setBusy(false)
    }
  }

  const handleSuggestIcp = async () => {
    const desc = [form.offering, form.target_audience, form.ideal_customer_profile].filter(Boolean).join(' ').trim()
    if (desc.length < 8) {
      setError('Enter a product description or target audience (at least 8 characters) to suggest ICP filters.')
      return
    }
    setSuggestingIcp(true)
    setError('')
    try {
      const { data } = await onboardingAPI.suggestIcp(desc.slice(0, 2000))
      const industries = data.target_industries || form.target_industries
      const locations = data.target_locations || form.target_locations
      setForm((prev) => ({
        ...prev,
        target_industries: industries,
        target_locations: locations,
        target_audience: prev.target_audience || data.ideal_customer_description || '',
        ideal_customer_profile: prev.ideal_customer_profile || data.ideal_customer_description || '',
      }))
      setIndustryInput((industries || []).join(', '))
      setLocationInput((locations || []).join(', '))
    } catch (err) {
      setError(errorText(err, 'Could not suggest ICP filters.'))
    } finally {
      setSuggestingIcp(false)
    }
  }

  const startDiscovery = async () => {
    setBusy(true)
    setError('')
    try {
      const audience = [form.target_audience, form.ideal_customer_profile, form.offering].filter(Boolean).join(' ').trim()
      if (!audience) {
        setError('Add a target audience or offering before discovery.')
        setBusy(false)
        return
      }
      const quantity = Math.min(Number(form.requested_lead_quantity) || 25, 100)
      const { data } = await api.post('/api/lead-discovery/start', {
        keywords: audience.slice(0, 500),
        location: form.target_locations?.[0] || undefined,
        industry: form.target_industries?.[0] || undefined,
        max_results: quantity,
        limit: quantity,
      })
      setJob(data)
      setJobProgress(0)
      await persistProgress(2, { discovery_job_id: data.id })
    } catch (err) {
      setError(errorText(err, 'Discovery could not be started.'))
    } finally {
      setBusy(false)
    }
  }

  const cancelDiscovery = async () => {
    if (!job?.id) return
    try {
      const { data } = await api.post(`/api/lead-discovery/${job.id}/cancel`)
      setJob(data)
    } catch (err) {
      setError(errorText(err, 'Could not cancel discovery job.'))
    }
  }

  useEffect(() => {
    if (!job?.id) return undefined
    let cancelled = false
    if (job.status === 'completed') {
      loadLeads()
      return undefined
    }
    if (job.status === 'failed' || job.status === 'cancelled') {
      if (job.status === 'failed' && job.error_message) {
        setError(job.error_message)
      }
      return undefined
    }
    const timer = setInterval(async () => {
      try {
        const { data } = await api.get(`/api/lead-discovery/${job.id}`)
        if (!cancelled) {
          setJob(data?.job || data)
          if (typeof data?.progress_percent === 'number') {
            setJobProgress(data.progress_percent)
          }
        }
      } catch (err) {
        if (!cancelled) setError(errorText(err, 'Discovery progress could not be refreshed.'))
      }
    }, 4000)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [job?.id, job?.status, loadLeads])

  const toggleLeadSelection = (leadId) => {
    setSelectedLeadIds((prev) => {
      if (prev.includes(leadId)) {
        setExcludedLeadIds((ex) => (ex.includes(leadId) ? ex : [...ex, leadId]))
        return prev.filter((id) => id !== leadId)
      }
      setExcludedLeadIds((ex) => ex.filter((id) => id !== leadId))
      return [...prev, leadId]
    })
  }

  const addSelectedLeadIds = (newIds) => {
    setSelectedLeadIds((prev) => Array.from(new Set([...prev, ...newIds])))
    setExcludedLeadIds((ex) => ex.filter((id) => !newIds.includes(id)))
  }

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

  const loadPreflight = useCallback(async () => {
    // Handled by shared CampaignPreflightPanel when mounted
  }, [])

  const launch = async () => {
    if (!guided) return
    setBusy(true)
    setError('')
    try {
      await onboardingAPI.launchGuided(guided.id, {
        confirm,
        acknowledge_warnings: ack,
      })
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
  const blockers = useMemo(() => findings.filter((f) => f.severity === 'blocker'), [findings])
  const warnings = useMemo(() => findings.filter((f) => f.severity === 'warning'), [findings])
  const passed = useMemo(() => findings.filter((f) => f.severity === 'pass'), [findings])

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-4 sm:p-8">
      <header className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <p className="text-xs font-bold uppercase tracking-wider text-brand-600">Unified Campaign Studio</p>
          <h1 className="font-display text-3xl font-extrabold text-ink-900">
            {guided?.campaign_name || 'Create Outbound Campaign'}
          </h1>
          <p className="mt-1 text-sm text-ink-600">
            Progress saves automatically. No emails are sent until you resolve readiness checks and confirm launch in Step 6.
          </p>
        </div>
        {guided?.campaign_id && (
          <Link
            to={`/campaigns/${guided.campaign_id}`}
            className="text-xs font-bold text-brand-600 hover:underline shrink-0"
          >
            Open in Campaign Editor
          </Link>
        )}
      </header>

      {/* 6-Step Progress Indicator */}
      <nav aria-label="Campaign Studio steps">
        <ol className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
          {STUDIO_STEPS.map((s) => {
            const unlocked = s.num === 1 || Boolean(guided)
            const isActive = activeStep === s.num
            return (
              <li key={s.num}>
                <button
                  type="button"
                  disabled={!unlocked}
                  onClick={() => unlocked && setActiveStep(s.num)}
                  aria-current={isActive ? 'step' : undefined}
                  className={`w-full rounded-xl px-3 py-2 text-left text-xs font-semibold transition-all ${
                    isActive
                      ? 'bg-brand-500 text-white shadow-sm'
                      : unlocked
                      ? 'bg-surface-0 border border-border-subtle text-ink-800 hover:border-brand-400'
                      : 'bg-surface-1 text-ink-400 cursor-not-allowed'
                  }`}
                >
                  {s.num}. {s.label}
                </button>
              </li>
            )
          })}
        </ol>
      </nav>

      {error && (
        <Alert variant="destructive">
          <AlertDescription>{typeof error === 'string' ? error : 'Something went wrong.'}</AlertDescription>
        </Alert>
      )}

      {/* Step 1: Campaign Objective */}
      {activeStep === 1 && (
        <form onSubmit={handleStep1Submit} className="glass-card space-y-4 rounded-3xl border border-border-subtle p-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <h2 className="text-lg font-display font-bold text-ink-900">Step 1: Campaign Objective &amp; ICP</h2>
            <Button type="button" size="sm" variant="secondary" onClick={handleSuggestIcp} loading={suggestingIcp}>
              <Sparkles className="w-3.5 h-3.5 mr-1" /> Suggest ICP Filters
            </Button>
          </div>

          <Input
            label="Campaign name"
            value={form.name}
            onChange={(event) => setForm({ ...form, name: event.target.value })}
            required
          />
          <label className="block text-xs font-medium text-ink-600">
            Product or service description
            <textarea
              className="mt-1.5 min-h-20 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm text-ink-900"
              value={form.offering}
              onChange={(event) => setForm({ ...form, offering: event.target.value })}
            />
          </label>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block text-xs font-medium text-ink-600">
              Target audience
              <textarea
                className="mt-1.5 min-h-20 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm text-ink-900"
                value={form.target_audience}
                onChange={(event) => setForm({ ...form, target_audience: event.target.value })}
              />
            </label>
            <label className="block text-xs font-medium text-ink-600">
              Ideal customer profile (ICP)
              <textarea
                className="mt-1.5 min-h-20 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm text-ink-900"
                value={form.ideal_customer_profile}
                onChange={(event) => setForm({ ...form, ideal_customer_profile: event.target.value })}
              />
            </label>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <Input
              label="Target industries (comma-separated)"
              value={industryInput}
              onChange={(event) => setIndustryInput(event.target.value)}
            />
            <Input
              label="Target locations (comma-separated)"
              value={locationInput}
              onChange={(event) => setLocationInput(event.target.value)}
            />
            <Input
              label="Desired qualified leads (1-100)"
              type="number"
              min="1"
              max="100"
              value={form.requested_lead_quantity}
              onChange={(event) => setForm({ ...form, requested_lead_quantity: Number(event.target.value) })}
            />
          </div>
          <Input
            label="Campaign objective"
            value={form.objective}
            onChange={(event) => setForm({ ...form, objective: event.target.value })}
          />
          <div className="flex justify-end pt-2">
            <Button type="submit" loading={busy}>
              {guided ? 'Save & Continue to Sourcing' : 'Save Draft & Continue'}
            </Button>
          </div>
        </form>
      )}

      {/* Step 2: Lead Sourcing */}
      {activeStep === 2 && guided && (
        <StudioSourcingStep
          form={form}
          guided={guided}
          job={job}
          jobProgress={jobProgress}
          onStartDiscovery={startDiscovery}
          onCancelDiscovery={cancelDiscovery}
          selectedLeadIds={selectedLeadIds}
          onToggleLeadId={toggleLeadSelection}
          onAddLeadIds={addSelectedLeadIds}
          onLeadsUpdated={loadLeads}
          busy={busy}
          onBack={() => persistProgress(1)}
          onNext={() => persistProgress(3)}
        />
      )}

      {/* Step 3: Qualification & Lead Review */}
      {activeStep === 3 && guided && (
        <StudioQualificationStep
          guided={guided}
          leads={leads}
          enrolledLeads={enrolledLeads}
          explanations={explanations}
          research={research}
          selectedLeadIds={selectedLeadIds}
          excludedLeadIds={excludedLeadIds}
          onToggleLead={toggleLeadSelection}
          onResearchLead={researchLead}
          onLeadsRefreshed={async () => {
            await Promise.all([loadLeads(), loadCampaignAssets(guided.campaign_id)])
          }}
          busy={busy}
          onBack={() => persistProgress(2)}
          onNext={() => persistProgress(4)}
        />
      )}

      {/* Step 4: Email & Sequence Setup */}
      {activeStep === 4 && guided && (
        <StudioSequenceStep
          guided={guided}
          form={form}
          leads={leads}
          steps={sequenceSteps}
          onStepsChanged={() => loadCampaignAssets(guided.campaign_id)}
          onBack={() => persistProgress(3)}
          onNext={() => persistProgress(5)}
        />
      )}

      {/* Step 5: Campaign Preflight */}
      {activeStep === 5 && guided && (
        <section className="glass-card rounded-3xl border border-border-subtle p-6 space-y-5">
          <CampaignPreflightPanel
            campaignId={guided.campaign_id}
            initialPreflight={preflight}
            onPreflightLoaded={setPreflight}
            title="Step 5: Campaign Preflight"
          />

          <div className="flex items-center justify-between pt-4 border-t border-border-subtle">
            <Button type="button" variant="secondary" onClick={() => persistProgress(4)}>Back</Button>
            <Button type="button" onClick={() => setActiveStep(6)} disabled={Boolean(preflight && !preflight.ready)}>
              Continue to Launch
            </Button>
          </div>
        </section>
      )}

      {/* Step 6: Launch */}
      {activeStep === 6 && guided && (
        <section className="glass-card rounded-3xl border border-border-subtle p-6 space-y-4">
          <h2 className="text-lg font-display font-bold text-ink-900">Step 6: Confirm &amp; Launch</h2>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div className="rounded-xl bg-surface-1 border border-border-subtle p-3">
              <div className="text-ink-400 font-bold uppercase">Enrolled Leads</div>
              <div className="text-lg font-bold text-ink-900 mt-0.5">{enrolledLeads.length}</div>
            </div>
            <div className="rounded-xl bg-surface-1 border border-border-subtle p-3">
              <div className="text-ink-400 font-bold uppercase">Sequence Steps</div>
              <div className="text-lg font-bold text-ink-900 mt-0.5">{sequenceSteps.length}</div>
            </div>
            <div className="rounded-xl bg-surface-1 border border-border-subtle p-3">
              <div className="text-ink-400 font-bold uppercase">Preflight Status</div>
              <div className={`text-lg font-bold mt-0.5 ${preflight?.ready ? 'text-emerald-600' : 'text-red-600'}`}>
                {preflight?.ready ? 'Ready' : 'Blocked'}
              </div>
            </div>
          </div>

          {warnings.length > 0 && (
            <label className="flex items-center gap-2 text-sm text-ink-800">
              <input type="checkbox" checked={ack} onChange={(event) => setAck(event.target.checked)} />
              I have reviewed the {warnings.length} preflight warning(s).
            </label>
          )}
          <label className="flex items-center gap-2 text-sm text-ink-800">
            <input type="checkbox" checked={confirm} onChange={(event) => setConfirm(event.target.checked)} />
            I explicitly approve launching this campaign.
          </label>

          <div className="flex items-center justify-between pt-4 border-t border-border-subtle">
            <Button type="button" variant="secondary" onClick={() => setActiveStep(5)}>Back to Preflight</Button>
            <Button
              type="button"
              onClick={launch}
              loading={busy}
              disabled={!confirm || (warnings.length > 0 && !ack) || Boolean(preflight && !preflight.ready)}
            >
              Launch Campaign
            </Button>
          </div>
        </section>
      )}
    </div>
  )
}
