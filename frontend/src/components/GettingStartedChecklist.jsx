import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { errorText, onboardingAPI } from '../api/onboarding'
import Button from './ui/Button'

export default function GettingStartedChecklist() {
  const [progress, setProgress] = useState(null)
  const [notice, setNotice] = useState('')

  const load = () => {
    onboardingAPI.progress().then(({ data }) => setProgress(data)).catch(() => setProgress(null))
  }

  useEffect(() => { load() }, [])

  const next = progress?.recommended_next
  const visible = useMemo(() => progress?.show, [progress])
  if (!visible) return null

  const update = async (payload) => {
    try {
      const { data } = await onboardingAPI.updateProgress(payload)
      setProgress(data)
    } catch (err) {
      setNotice(errorText(err, 'Could not update the checklist.'))
    }
  }

  if (progress.minimized) {
    return (
      <section className="dashboard-panel flex items-center justify-between gap-3 rounded-2xl p-4">
        <p className="text-sm font-semibold text-ink-900">
          Getting started · {progress.completed_count}/{progress.total}
        </p>
        <Button variant="secondary" size="sm" onClick={() => update({ minimized: false })}>Show steps</Button>
      </section>
    )
  }

  return (
    <section aria-labelledby="getting-started-title" className="dashboard-panel rounded-2xl p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="getting-started-title" className="text-base font-bold text-ink-900">Tutorial: first campaign and leads</h2>
          <p className="mt-1 text-sm text-ink-600">{progress.completed_count} of {progress.total} complete · {progress.percent}%</p>
          <p className="mt-1 text-xs text-ink-500">Start with a campaign, then discover leads. Open the walkthrough if you want the steps beside you.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to="/getting-started" className="text-xs font-semibold text-brand-600 hover:underline">Open walkthrough</Link>
          <Button variant="ghost" size="sm" onClick={() => update({ minimized: true })}>Minimize</Button>
          <Button variant="ghost" size="sm" onClick={() => update({ dismissed: true })}>Dismiss</Button>
        </div>
      </div>
      {notice && <p className="mt-3 text-sm text-amber-700" role="status">{notice}</p>}
      <div className="mt-3 h-2 overflow-hidden rounded-full bg-ink-100" aria-hidden="true">
        <div className="h-full bg-brand-500" style={{ width: `${progress.percent}%` }} />
      </div>
      <ol className="mt-4 grid gap-2">
        {progress.items.map((item) => (
          <li key={item.id} className="flex items-start justify-between gap-3 rounded-xl border border-border-subtle px-3 py-2">
            <div>
              <p className="text-sm font-semibold text-ink-900">
                <span className={item.complete ? 'text-emerald-600' : 'text-ink-400'}>{item.complete ? 'Done' : 'Open'}</span>
                {' · '}{item.title}
                {next?.id === item.id && <span className="ml-2 text-[10px] font-bold uppercase text-brand-600">Next</span>}
              </p>
              <p className="text-xs text-ink-500">{item.description}</p>
            </div>
            {!item.complete && (
              <Link to={item.action_path} className="shrink-0 text-xs font-semibold text-brand-600 hover:underline">
                {item.action_label}
              </Link>
            )}
          </li>
        ))}
      </ol>
    </section>
  )
}
