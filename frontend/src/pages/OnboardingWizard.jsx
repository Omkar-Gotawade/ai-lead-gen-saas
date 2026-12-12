import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { errorText, onboardingAPI } from '../api/onboarding'
import Button from '../components/ui/Button'
import Input from '../components/ui/Input'
import { Alert, AlertDescription } from '../components/ui/Alert'

const ROLES = [
  ['founder', 'Founder or business owner'],
  ['sales', 'Sales professional'],
  ['agency', 'Marketing agency'],
  ['freelancer', 'Lead generation freelancer'],
  ['business_development', 'Business development professional'],
  ['startup_team', 'Startup team'],
  ['other', 'Other'],
]

const GOALS = [
  ['book_meetings', 'Book sales meetings'],
  ['qualified_leads', 'Generate qualified leads'],
  ['acquire_customers', 'Acquire new customers'],
  ['partnerships', 'Build business partnerships'],
  ['promote_offer', 'Promote a product or service'],
  ['other', 'Other'],
]

const VOLUMES = [
  ['1-50', '1–50 prospects'],
  ['51-200', '51–200 prospects'],
  ['201-500', '201–500 prospects'],
  ['501-1000', '501–1,000 prospects'],
  ['1000+', 'More than 1,000 prospects'],
]

const EMPTY = {
  role: '',
  company_name: '',
  website: '',
  industry: '',
  business_model: '',
  business_description: '',
  value_proposition: '',
  products_and_services: '',
  ideal_customer_description: '',
  target_industries: '',
  target_job_titles: '',
  target_company_sizes: '',
  target_locations: '',
  customer_pain_points: '',
  exclusion_criteria: '',
  outreach_goals: [],
  outreach_volume: '',
  email_tone: '',
  call_to_action: '',
  preferred_language: '',
}

const asText = (value) => {
  if (Array.isArray(value)) return value.join(', ')
  return typeof value === 'string' ? value : ''
}
const listText = (value) => asText(value)
const splitList = (value) => asText(value).split(',').map((item) => item.trim()).filter(Boolean)
const asGoals = (value) => (Array.isArray(value) ? value.filter((item) => typeof item === 'string') : [])

export default function OnboardingWizard() {
  const navigate = useNavigate()
  const [step, setStep] = useState(1)
  const [form, setForm] = useState(EMPTY)
  const [analysis, setAnalysis] = useState(null)
  const [suggestions, setSuggestions] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const skipNextSave = useRef(true)

  useEffect(() => {
    let ignore = false
    Promise.all([onboardingAPI.state(), onboardingAPI.profile()])
      .then(([stateRes, profileRes]) => {
        if (ignore) return
        const draft = stateRes.data?.draft || {}
        const profile = profileRes.data || {}
        setStep(stateRes.data?.current_step || 1)
        setForm({
          ...EMPTY,
          ...profile,
          ...draft,
          products_and_services: listText(draft.products_and_services || profile.products_and_services),
          target_industries: listText(draft.target_industries || profile.target_industries),
          target_job_titles: listText(draft.target_job_titles || profile.target_job_titles),
          target_company_sizes: listText(draft.target_company_sizes || profile.target_company_sizes),
          target_locations: listText(draft.target_locations || profile.target_locations),
          customer_pain_points: listText(draft.customer_pain_points || profile.customer_pain_points),
          outreach_goals: asGoals(draft.outreach_goals).length ? asGoals(draft.outreach_goals) : asGoals(profile.outreach_goals),
        })
        skipNextSave.current = true
      })
      .catch(() => setError('Could not load your saved onboarding draft.'))
      .finally(() => { if (!ignore) setLoading(false) })
    return () => { ignore = true }
  }, [])

  useEffect(() => {
    if (loading) return undefined
    if (skipNextSave.current) {
      skipNextSave.current = false
      return undefined
    }
    const timer = setTimeout(() => {
      const draft = {
        role: asText(form.role),
        company_name: asText(form.company_name),
        website: asText(form.website),
        industry: asText(form.industry),
        business_model: asText(form.business_model),
        business_description: asText(form.business_description),
        value_proposition: asText(form.value_proposition),
        products_and_services: asText(form.products_and_services),
        ideal_customer_description: asText(form.ideal_customer_description),
        target_industries: asText(form.target_industries),
        target_job_titles: asText(form.target_job_titles),
        target_company_sizes: asText(form.target_company_sizes),
        target_locations: asText(form.target_locations),
        customer_pain_points: asText(form.customer_pain_points),
        exclusion_criteria: asText(form.exclusion_criteria),
        outreach_goals: asGoals(form.outreach_goals),
        outreach_volume: asText(form.outreach_volume),
        email_tone: asText(form.email_tone),
        call_to_action: asText(form.call_to_action),
        preferred_language: asText(form.preferred_language),
      }
      onboardingAPI.updateState({ action: 'draft', step, draft }).catch(() => {})
    }, 800)
    return () => clearTimeout(timer)
  }, [form, step, loading])

  const set = (key) => (event) => setForm((current) => ({ ...current, [key]: event.target.value }))

  const validate = () => {
    if (step === 1 && !form.role) return 'Choose how you will use Prosario.'
    if (step === 2 && (!asText(form.company_name).trim() || !asText(form.industry).trim() || !asText(form.business_description).trim() || !asText(form.value_proposition).trim())) {
      return 'Company name, industry, description, and value proposition are required. Website is optional.'
    }
    if (step === 3 && !asText(form.ideal_customer_description).trim() && !asText(form.target_industries).trim() && !asText(form.target_job_titles).trim()) {
      return 'Describe the ideal customer or add at least one industry or job title.'
    }
    if (step === 4 && asGoals(form.outreach_goals).length === 0) return 'Choose an outreach goal.'
    return ''
  }

  const profilePayload = () => {
    if (step === 1) return { role: form.role }
    if (step === 2) {
      return {
        company_name: asText(form.company_name),
        website: asText(form.website),
        industry: asText(form.industry),
        business_model: asText(form.business_model),
        business_description: asText(form.business_description),
        value_proposition: asText(form.value_proposition),
        products_and_services: splitList(form.products_and_services),
      }
    }
    if (step === 3) {
      return {
        ideal_customer_description: asText(form.ideal_customer_description),
        target_industries: splitList(form.target_industries),
        target_job_titles: splitList(form.target_job_titles),
        target_company_sizes: splitList(form.target_company_sizes),
        target_locations: splitList(form.target_locations),
        customer_pain_points: splitList(form.customer_pain_points),
        exclusion_criteria: asText(form.exclusion_criteria),
      }
    }
    return {
      outreach_goals: asGoals(form.outreach_goals),
      outreach_volume: asText(form.outreach_volume),
      email_tone: asText(form.email_tone),
      call_to_action: asText(form.call_to_action),
      preferred_language: asText(form.preferred_language),
    }
  }

  const continueStep = async () => {
    const message = validate()
    if (message) {
      setError(message)
      return
    }
    setSaving(true)
    setError('')
    try {
      await onboardingAPI.saveProfile(profilePayload())
      if (step < 4) {
        const { data } = await onboardingAPI.updateState({ action: 'save_step', step, draft: form })
        setStep(data.current_step || step + 1)
      } else {
        await onboardingAPI.updateState({ action: 'complete', step: 4, draft: form })
        navigate('/campaigns/guided')
      }
    } catch (err) {
      setError(errorText(err, 'Could not save this step.'))
    } finally {
      setSaving(false)
    }
  }

  const back = async () => {
    const previous = Math.max(1, step - 1)
    setStep(previous)
    await onboardingAPI.updateState({ action: 'back', step, draft: form }).catch(() => {})
  }

  const analyze = async () => {
    setSaving(true)
    setError('')
    try {
      const { data } = await onboardingAPI.analyzeWebsite(form.website)
      setAnalysis(data)
      if (data.status === 'failed') setError(data.error || 'Website analysis failed. You can continue manually.')
    } catch (err) {
      setError(errorText(err, 'Website analysis is unavailable. Continue with manual details.'))
    } finally {
      setSaving(false)
    }
  }

  const applyField = (key, value) => {
    const text = Array.isArray(value) ? value.join(', ') : value
    if (!text) return
    setForm((current) => ({ ...current, [key]: text }))
  }

  const suggest = async () => {
    setSaving(true)
    setError('')
    try {
      const { data } = await onboardingAPI.suggestIcp(form.ideal_customer_description)
      setSuggestions(data)
    } catch (err) {
      setError(errorText(err, 'Could not read that description.'))
    } finally {
      setSaving(false)
    }
  }

  const toggleGoal = (goal) => {
    setForm((current) => {
      const goals = asGoals(current.outreach_goals)
      return {
        ...current,
        outreach_goals: goals.includes(goal) ? goals.filter((item) => item !== goal) : [...goals, goal],
      }
    })
  }

  if (loading) return <p className="p-8 text-sm text-ink-500" role="status">Loading your onboarding draft…</p>

  return (
    <div className="mx-auto max-w-3xl space-y-6 p-4 sm:p-8">
      <header>
        <p className="text-xs font-bold uppercase tracking-wider text-brand-600">Business setup · Step {step} of 4</p>
        <div className="mt-3 grid grid-cols-4 gap-2" aria-hidden="true">
          {[1, 2, 3, 4].map((value) => (
            <div key={value} className={`h-1.5 rounded-full ${value <= step ? 'bg-brand-500' : 'bg-ink-100'}`} />
          ))}
        </div>
      </header>
      {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}

      {step === 1 && (
        <fieldset className="glass-card space-y-3 rounded-3xl border border-border-subtle p-5">
          <legend className="px-1 text-lg font-bold text-ink-900">How will you be using Prosario?</legend>
          {ROLES.map(([value, label]) => (
            <label key={value} className="flex items-center gap-3 rounded-xl border border-border-subtle px-3 py-2 text-sm text-ink-800">
              <input type="radio" name="role" value={value} checked={form.role === value} onChange={set('role')} />
              {label}
            </label>
          ))}
        </fieldset>
      )}

      {step === 2 && (
        <div className="glass-card space-y-4 rounded-3xl border border-border-subtle p-5">
          <h2 className="text-lg font-bold text-ink-900">Tell Prosario about the business</h2>
          <Input label="Company or business name" value={form.company_name} onChange={set('company_name')} required />
          <Input label="Company website URL (optional)" value={form.website} onChange={set('website')} placeholder="https://example.com" />
          <Button type="button" variant="secondary" onClick={analyze} loading={saving} disabled={!form.website.trim()}>Analyze website</Button>
          {analysis?.result && (
            <div className="rounded-2xl border border-border-subtle p-3 text-sm">
              <p className="font-semibold text-ink-900">Review suggestions before they are saved</p>
              <p className="mt-1 text-xs text-ink-500">{analysis.result.message}</p>
              {['company_name', 'industry', 'business_description', 'value_proposition'].map((key) => (
                analysis.result[key] ? (
                  <div key={key} className="mt-2 flex items-start justify-between gap-3">
                    <p><span className="font-semibold">{key.replace(/_/g, ' ')}:</span> {analysis.result[key]}</p>
                    <Button type="button" size="sm" variant="secondary" onClick={() => applyField(key, analysis.result[key])}>Use</Button>
                  </div>
                ) : null
              ))}
            </div>
          )}
          <Input label="Industry" value={form.industry} onChange={set('industry')} required />
          <Input label="Business model (optional)" value={form.business_model} onChange={set('business_model')} />
          <label className="block text-xs font-medium text-ink-600">Product or service description
            <textarea className="mt-1.5 min-h-24 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm text-ink-900" value={form.business_description} onChange={set('business_description')} required />
          </label>
          <label className="block text-xs font-medium text-ink-600">Primary value proposition
            <textarea className="mt-1.5 min-h-20 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm text-ink-900" value={form.value_proposition} onChange={set('value_proposition')} required />
          </label>
          <Input label="Products and services (optional, comma separated)" value={form.products_and_services} onChange={set('products_and_services')} />
        </div>
      )}

      {step === 3 && (
        <div className="glass-card space-y-4 rounded-3xl border border-border-subtle p-5">
          <h2 className="text-lg font-bold text-ink-900">Define the ideal customer</h2>
          <label className="block text-xs font-medium text-ink-600">Ideal customer description
            <textarea className="mt-1.5 min-h-24 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm text-ink-900" value={form.ideal_customer_description} onChange={set('ideal_customer_description')} placeholder="I want to target founders of B2B SaaS companies in the United States with 10–50 employees who need help generating qualified sales leads." />
          </label>
          <Button type="button" variant="secondary" onClick={suggest} loading={saving} disabled={form.ideal_customer_description.trim().length < 8}>Suggest filters</Button>
          {suggestions && (
            <div className="rounded-2xl border border-border-subtle p-3 text-sm">
              <p className="text-xs text-ink-500">These filters were extracted from your description. Apply only the ones you want to keep.</p>
              {['target_industries', 'target_job_titles', 'target_company_sizes', 'target_locations', 'customer_pain_points'].map((key) => (
                <div key={key} className="mt-2 flex items-start justify-between gap-3">
                  <p><span className="font-semibold">{key.replace(/_/g, ' ')}:</span> {(suggestions[key] || []).join(', ') || 'Unknown'}</p>
                  {(suggestions[key] || []).length > 0 && (
                    <Button type="button" size="sm" variant="secondary" onClick={() => applyField(key, suggestions[key])}>Use</Button>
                  )}
                </div>
              ))}
            </div>
          )}
          <Input label="Target industries" value={form.target_industries} onChange={set('target_industries')} />
          <Input label="Target job titles" value={form.target_job_titles} onChange={set('target_job_titles')} />
          <Input label="Target company sizes (optional)" value={form.target_company_sizes} onChange={set('target_company_sizes')} />
          <Input label="Target locations (optional)" value={form.target_locations} onChange={set('target_locations')} />
          <Input label="Customer pain points (optional)" value={form.customer_pain_points} onChange={set('customer_pain_points')} />
          <Input label="Exclusion criteria (optional)" value={form.exclusion_criteria} onChange={set('exclusion_criteria')} />
        </div>
      )}

      {step === 4 && (
        <div className="glass-card space-y-4 rounded-3xl border border-border-subtle p-5">
          <fieldset>
            <legend className="text-lg font-bold text-ink-900">What would you like to achieve with Prosario?</legend>
            <div className="mt-3 space-y-2">
              {GOALS.map(([value, label]) => (
                <label key={value} className="flex items-center gap-3 text-sm text-ink-800">
                  <input type="checkbox" checked={asGoals(form.outreach_goals).includes(value)} onChange={() => toggleGoal(value)} />
                  {label}
                </label>
              ))}
            </div>
          </fieldset>
          <label className="block text-xs font-medium text-ink-600">Estimated monthly outreach volume (optional)
            <select className="mt-1.5 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2.5 text-sm" value={form.outreach_volume} onChange={set('outreach_volume')}>
              <option value="">No preference</option>
              {VOLUMES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <Input label="Preferred email tone (optional)" value={form.email_tone} onChange={set('email_tone')} placeholder="professional" />
          <Input label="Preferred call to action (optional)" value={form.call_to_action} onChange={set('call_to_action')} />
          <Input label="Preferred outreach language (optional)" value={form.preferred_language} onChange={set('preferred_language')} placeholder="English" />
          <p className="text-xs text-ink-500">These preferences guide recommendations. They do not raise sending limits or authorize email.</p>
        </div>
      )}

      <div className="flex items-center justify-between gap-3">
        <Button type="button" variant="secondary" onClick={back} disabled={step === 1}>Back</Button>
        <div className="flex gap-2">
          <Button type="button" variant="ghost" onClick={async () => { await onboardingAPI.updateState({ action: 'skip', draft: form }); navigate('/dashboard') }}>Skip for now</Button>
          <Button type="button" onClick={continueStep} loading={saving}>{step === 4 ? 'Finish and create a campaign' : 'Continue'}</Button>
        </div>
      </div>
    </div>
  )
}
