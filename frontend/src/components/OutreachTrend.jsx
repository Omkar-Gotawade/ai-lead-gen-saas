import { useEffect, useState } from 'react'
import api from '../api'

export default function OutreachTrend({ userId }) {
  const [days, setDays] = useState(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    const today = new Date()
    const start = new Date(today)
    start.setUTCDate(start.getUTCDate() - 6)
    api.get(`/api/metrics/org/${userId}/timeline`, {
      params: { period: 'daily', since: start.toISOString().slice(0, 10), until: today.toISOString().slice(0, 10) },
      signal: controller.signal,
      timeout: 10000,
    }).then(({ data }) => {
      if (!controller.signal.aborted) setDays(data.data)
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true)
    })
    return () => controller.abort()
  }, [userId])

  return <OutreachTrendChart days={days} failed={failed} />
}

export function OutreachTrendChart({ days, failed = false, className = 'dashboard-panel rounded-2xl p-4 sm:p-5', heading: Heading = 'h2' }) {
  const hasActivity = days?.some(day => day.sent || day.replies)
  const peak = Math.max(1, ...(days ?? []).map(day => Math.max(day.sent, day.replies)))

  return (
    <section className={className} aria-label="Seven-day outreach trend">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <Heading className="font-bold text-ink-900">Sends and replies</Heading>
        <span className="text-sm text-ink-600">Last 7 days</span>
      </div>
      {hasActivity ? (
        <>
          <div className="mt-3 flex gap-4 text-xs text-ink-700">
            <span><span className="inline-block h-2 w-2 rounded-sm bg-blue-500" /> Sent</span>
            <span><span className="inline-block h-2 w-2 rounded-sm bg-teal-500" /> Replies</span>
          </div>
          <ul className="mt-3 grid grid-cols-7 gap-1 text-center text-xs text-ink-700">
            {days.map(day => (
              <li key={day.date} title={`${day.date}: ${day.sent} sent, ${day.replies} replies`}>
                <span className="sr-only">{day.date}, {day.sent} sent, {day.replies} replies</span>
                <div aria-hidden="true" className="flex h-16 items-end justify-center gap-1 border-b border-border-muted">
                  <span className="w-2 rounded-t bg-blue-500" style={{ height: `${100 * day.sent / peak}%` }} />
                  <span className="w-2 rounded-t bg-teal-500" style={{ height: `${100 * day.replies / peak}%` }} />
                </div>
                <span aria-hidden="true">{new Date(day.date + 'T12:00:00Z').toLocaleDateString(undefined, { weekday: 'short', timeZone: 'UTC' })}</span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="mt-3 text-sm text-ink-600" role="status">
          {failed ? 'Trend data is unavailable.' : days ? 'No sends or replies in the last 7 days.' : 'Loading activity…'}
        </p>
      )}
    </section>
  )
}
