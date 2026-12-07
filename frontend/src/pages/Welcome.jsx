import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Compass, Play, SkipForward } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { errorText, onboardingAPI } from '../api/onboarding'
import Button from '../components/ui/Button'
import { Alert, AlertDescription } from '../components/ui/Alert'

export default function Welcome() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const firstName = user?.full_name?.trim().split(/\s+/)[0] || 'there'

  useEffect(() => {
    onboardingAPI.state().then(({ data }) => {
      if (data && data.enabled === false) navigate('/dashboard', { replace: true })
      if (data && !data.show_welcome) navigate('/dashboard', { replace: true })
    }).catch(() => {})
  }, [navigate])

  const choose = async (action, path) => {
    setBusy(action)
    setError('')
    try {
      if (action !== 'demo') {
        await onboardingAPI.updateState({ action: action === 'start' ? 'start' : 'skip' })
      }
      navigate(path)
    } catch (err) {
      setError(errorText(err, 'Could not save that choice. Try again.'))
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="mx-auto flex min-h-[70vh] max-w-3xl items-center px-4 py-10">
      <section className="glass-card w-full rounded-3xl border border-border-subtle p-6 sm:p-10">
        <p className="text-xs font-bold uppercase tracking-wider text-brand-600">Prosario</p>
        <h1 className="mt-2 font-display text-3xl font-extrabold text-ink-900 sm:text-4xl">
          Welcome to Prosario, {firstName}!
        </h1>
        <p className="mt-3 max-w-2xl text-sm leading-relaxed text-ink-600">
          Find the right prospects, understand their business, create personalized outreach and manage your campaigns — all from one intelligent workspace.
        </p>
        {error && (
          <Alert variant="destructive" className="mt-4">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}
        <div className="mt-8 grid gap-3">
          <Button
            onClick={() => choose('start', '/getting-started')}
            loading={busy === 'start'}
            icon={<Play className="h-4 w-4" aria-hidden="true" />}
          >
            Get Started
          </Button>
          <p className="text-xs text-ink-500">
            Get Started opens a walkthrough that helps you create your first campaign, then find your first leads. Nothing is sent until you choose to launch.
          </p>
          <Button
            variant="secondary"
            onClick={() => choose('demo', '/demo')}
            loading={busy === 'demo'}
            icon={<Compass className="h-4 w-4" aria-hidden="true" />}
          >
            Explore Demo
          </Button>
          <Button
            variant="ghost"
            onClick={() => choose('skip', '/dashboard')}
            loading={busy === 'skip'}
            icon={<SkipForward className="h-4 w-4" aria-hidden="true" />}
          >
            Skip for Now
          </Button>
        </div>
        <p className="mt-4 text-xs text-ink-500">
          You can resume onboarding later from the dashboard or settings. Exploring the demo does not send email or use external credits.
        </p>
      </section>
    </div>
  )
}
