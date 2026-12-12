import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { errorText, onboardingAPI } from '../api/onboarding'
import Button from './ui/Button'
import Input from './ui/Input'
import { useToast } from '../context/ToastContext'

export default function BusinessProfileForm() {
  const toast = useToast()
  const [form, setForm] = useState(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    onboardingAPI.profile().then(({ data }) => setForm({
      company_name: data.company_name || '',
      website: data.website || '',
      industry: data.industry || '',
      business_description: data.business_description || '',
      value_proposition: data.value_proposition || '',
      ideal_customer_description: data.ideal_customer_description || '',
      email_tone: data.email_tone || '',
      call_to_action: data.call_to_action || '',
      preferred_language: data.preferred_language || '',
    })).catch(() => setForm(null))
  }, [])

  if (!form) return <p className="text-sm text-ink-500">Business profile is unavailable.</p>

  const set = (key) => (event) => setForm((current) => ({ ...current, [key]: event.target.value }))

  const save = async (event) => {
    event.preventDefault()
    setSaving(true)
    try {
      const { data } = await onboardingAPI.saveProfile(form)
      toast.success(data.completion_status === 'complete' ? 'Business profile saved.' : 'Draft saved. A few required fields are still open.')
    } catch (err) {
      toast.error(errorText(err, 'Could not save the business profile.'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={save} className="glass-card max-w-2xl space-y-4 rounded-3xl border border-border-subtle p-6">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-lg font-bold text-ink-900">Business profile</h2>
        <Link to="/onboarding" className="text-xs font-semibold text-brand-600">Resume onboarding</Link>
      </div>
      <p className="text-xs text-ink-500">Campaign-specific settings still override this profile. Saving it does not change campaigns that are already active.</p>
      <Input label="Company name" value={form.company_name} onChange={set('company_name')} />
      <Input label="Website (optional)" value={form.website} onChange={set('website')} />
      <Input label="Industry" value={form.industry} onChange={set('industry')} />
      <label className="block text-xs font-medium text-ink-600">Description
        <textarea className="mt-1.5 min-h-20 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm" value={form.business_description} onChange={set('business_description')} />
      </label>
      <label className="block text-xs font-medium text-ink-600">Value proposition
        <textarea className="mt-1.5 min-h-20 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm" value={form.value_proposition} onChange={set('value_proposition')} />
      </label>
      <label className="block text-xs font-medium text-ink-600">Ideal customer
        <textarea className="mt-1.5 min-h-20 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm" value={form.ideal_customer_description} onChange={set('ideal_customer_description')} />
      </label>
      <Input label="Email tone (optional)" value={form.email_tone} onChange={set('email_tone')} />
      <Input label="Call to action (optional)" value={form.call_to_action} onChange={set('call_to_action')} />
      <Input label="Language (optional)" value={form.preferred_language} onChange={set('preferred_language')} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={saving}>Save business profile</Button>
        <Button type="button" variant="secondary" onClick={() => onboardingAPI.resetGuidance().then(() => toast.success('Product tips can show again.'))}>Replay tips</Button>
      </div>
    </form>
  )
}
