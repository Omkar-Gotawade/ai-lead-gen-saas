import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { errorText, onboardingAPI } from '../api/onboarding'
import Button from '../components/ui/Button'
import { Alert, AlertDescription } from '../components/ui/Alert'

export default function DemoCampaign() {
  const [demo, setDemo] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    onboardingAPI.demo().then(({ data }) => setDemo(data)).catch((err) => {
      setError(errorText(err, 'The demonstration could not be loaded.'))
    })
  }, [])

  const attempt = async (action) => {
    setNotice('')
    try {
      await onboardingAPI.demoAction(action)
    } catch (err) {
      setNotice(errorText(err, 'Demo mode blocked that action.'))
    }
  }

  if (!demo && !error) return <p className="p-8 text-sm text-ink-500" role="status">Loading the demonstration…</p>

  return (
    <div className="mx-auto max-w-4xl space-y-5 p-4 sm:p-8">
      <header>
        <p className="text-xs font-bold uppercase tracking-wider text-amber-600">Demonstration data</p>
        <h1 className="mt-1 font-display text-3xl font-extrabold text-ink-900">Explore a sample campaign</h1>
        <p className="mt-2 text-sm text-ink-600">This workspace is isolated from your campaigns, leads, and analytics. It cannot send email or use external credits.</p>
      </header>
      {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
      {notice && <Alert><AlertDescription>{notice}</AlertDescription></Alert>}
      {demo && (
        <>
          <section className="glass-card rounded-3xl border border-border-subtle p-5">
            <h2 className="font-bold text-ink-900">{demo.campaign.name}</h2>
            <p className="text-sm text-ink-600">{demo.business_profile.company_name} · {demo.business_profile.industry}</p>
            <p className="mt-2 text-sm text-ink-700">{demo.business_profile.value_proposition}</p>
          </section>
          {demo.prospects.map((prospect) => (
            <section key={prospect.email} className="glass-card rounded-3xl border border-border-subtle p-5">
              <p className="text-[10px] font-bold uppercase text-amber-600">Sample prospect</p>
              <h2 className="font-bold text-ink-900">{prospect.name} · {prospect.title}</h2>
              <p className="text-sm text-ink-600">{prospect.company} · {prospect.email}</p>
              <p className="mt-2 text-sm text-ink-700">{prospect.why}</p>
            </section>
          ))}
          <section className="glass-card rounded-3xl border border-border-subtle p-5">
            <h2 className="font-bold text-ink-900">Sample email</h2>
            <p className="mt-2 text-sm font-semibold text-ink-800">{demo.emails[0].subject}</p>
            <pre className="mt-2 whitespace-pre-wrap text-sm text-ink-700">{demo.emails[0].body}</pre>
          </section>
          <section className="glass-card rounded-3xl border border-border-subtle p-5">
            <h2 className="font-bold text-ink-900">Sample readiness</h2>
            <p className="mt-2 text-sm text-ink-700">{demo.preflight.findings[0].message}</p>
            <p className="mt-2 text-xs text-ink-500">{demo.analytics.label}</p>
          </section>
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="secondary" onClick={() => attempt('send')}>Try sample send</Button>
            <Button type="button" variant="secondary" onClick={() => attempt('discover')}>Try sample discovery</Button>
            <Link to="/onboarding" className="inline-flex items-center rounded-lg bg-brand-500 px-4 py-2 text-sm font-semibold text-white">Create a real campaign</Link>
          </div>
        </>
      )}
    </div>
  )
}
