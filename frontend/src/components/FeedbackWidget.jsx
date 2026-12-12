import { useState } from 'react'
import { MessageSquare } from 'lucide-react'
import { errorText, onboardingAPI } from '../api/onboarding'
import Button from './ui/Button'
import { useToast } from '../context/ToastContext'

const CATEGORIES = [
  ['bug', 'Bug report'],
  ['feature_request', 'Feature request'],
  ['user_experience', 'User experience issue'],
  ['lead_quality', 'Lead quality issue'],
  ['ai_content', 'AI-generated content issue'],
  ['general', 'General feedback'],
]

export default function FeedbackWidget() {
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const [category, setCategory] = useState('general')
  const [description, setDescription] = useState('')
  const [rating, setRating] = useState('')
  const [sending, setSending] = useState(false)

  const submit = async (event) => {
    event.preventDefault()
    setSending(true)
    try {
      await onboardingAPI.feedback({
        category,
        description,
        rating: rating ? Number(rating) : null,
        page: window.location.pathname,
        context: { feature: document.title },
      })
      toast.success('Thanks. Your feedback was saved.')
      setDescription('')
      setOpen(false)
    } catch (err) {
      toast.error(errorText(err, 'Could not send feedback.'))
    } finally {
      setSending(false)
    }
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="inline-flex items-center gap-1.5 rounded-xl px-2.5 py-2 text-xs font-semibold text-ink-600 hover:bg-surface-1"
      >
        <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
        <span className="hidden sm:inline">Feedback</span>
      </button>
      {open && (
        <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 p-4 sm:items-center" role="presentation" onClick={() => setOpen(false)}>
          <form
            onClick={(event) => event.stopPropagation()}
            onSubmit={submit}
            className="glass-card w-full max-w-md rounded-2xl border border-border-subtle p-5"
            aria-labelledby="feedback-title"
          >
            <h2 id="feedback-title" className="text-lg font-bold text-ink-900">Send feedback</h2>
            <p className="mt-1 text-xs text-ink-500">We store the category, your note, this page, and an optional rating. Credentials and email content are not attached.</p>
            <label className="mt-4 block text-xs font-medium text-ink-600" htmlFor="feedback-category">Category</label>
            <select id="feedback-category" className="mt-1 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm text-ink-900" value={category} onChange={(event) => setCategory(event.target.value)}>
              {CATEGORIES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <label className="mt-3 block text-xs font-medium text-ink-600" htmlFor="feedback-body">Description</label>
            <textarea id="feedback-body" required minLength={4} className="mt-1 min-h-28 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm text-ink-900" value={description} onChange={(event) => setDescription(event.target.value)} />
            <label className="mt-3 block text-xs font-medium text-ink-600" htmlFor="feedback-rating">Rating (optional)</label>
            <select id="feedback-rating" className="mt-1 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm text-ink-900" value={rating} onChange={(event) => setRating(event.target.value)}>
              <option value="">No rating</option>
              {[1, 2, 3, 4, 5].map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
            <div className="mt-4 flex justify-end gap-2">
              <Button type="button" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
              <Button type="submit" loading={sending}>Submit</Button>
            </div>
          </form>
        </div>
      )}
    </>
  )
}
