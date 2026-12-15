import './AuthGlass.css'
import ThemeToggle from '../components/ui/ThemeToggle'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { earlyAccessAPI } from '../api'
import {
  Mail,
  User as UserIcon,
  Building2,
  Briefcase,
  MessageSquare,
  ArrowRight,
  CheckCircle,
  AlertCircle,
  Search,
  Shield,
  Sparkles,
  Clock,
} from 'lucide-react'

const ALPHA_HIGHLIGHTS = [
  'AI-powered lead discovery and qualification',
  'Preflight-checked outbound email sequences',
  'Built-in deliverability and domain health monitoring',
]

export default function RequestAccess() {
  const [mode, setMode] = useState('apply') // 'apply' | 'status'
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [companyName, setCompanyName] = useState('')
  const [role, setRole] = useState('')
  const [useCase, setUseCase] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [submittedApp, setSubmittedApp] = useState(null)

  const [statusToken, setStatusToken] = useState('')
  const [statusLoading, setStatusLoading] = useState(false)
  const [statusError, setStatusError] = useState('')
  const [statusResult, setStatusResult] = useState(null)

  const handleApply = async (e) => {
    e.preventDefault()
    setError('')

    const cleanName = fullName.trim()
    const cleanEmail = email.trim().toLowerCase()
    if (cleanName.length < 2) {
      setError('Please enter your full name (at least 2 characters).')
      return
    }
    if (!cleanEmail || !cleanEmail.includes('@')) {
      setError('Please enter a valid work email address.')
      return
    }

    setLoading(true)
    try {
      const res = await earlyAccessAPI.apply({
        email: cleanEmail,
        full_name: cleanName,
        company_name: companyName.trim() || undefined,
        role: role.trim() || undefined,
        use_case: useCase.trim() || undefined,
      })
      setSubmittedApp(res.data)
    } catch (err) {
      setError(
        err.response?.data?.detail ||
          'Unable to submit your early access request right now. Please try again.'
      )
    } finally {
      setLoading(false)
    }
  }

  const handleStatusCheck = async (e) => {
    e.preventDefault()
    setStatusError('')
    setStatusResult(null)

    const cleanToken = statusToken.trim()
    if (cleanToken.length < 16) {
      setStatusError('Please enter your status verification token.')
      return
    }

    setStatusLoading(true)
    try {
      const res = await earlyAccessAPI.getStatus(cleanToken)
      setStatusResult(res.data)
    } catch (err) {
      setStatusError(err.response?.data?.detail || 'Could not check status right now.')
    } finally {
      setStatusLoading(false)
    }
  }

  return (
    <div className="auth-shell auth-glass">
      <ThemeToggle className="auth-theme-toggle" />
      <div className="auth-bg">
        <div className="auth-orb auth-orb-1" />
        <div className="auth-orb auth-orb-2" />
        <div className="auth-orb auth-orb-3" />
        <div className="auth-grid" />
      </div>

      {/* Left panel */}
      <div className="auth-left">
        <Link to="/" className="auth-logo">
          <div className="auth-logo-icon">P</div>
          <span className="auth-logo-text">Prosario</span>
        </Link>

        <div className="auth-hero">
          <div className="auth-badge">
            <span className="auth-badge-dot" />
            Controlled Alpha Access
          </div>
          <h2 className="auth-headline">
            Request early access to<br />
            <span className="auth-headline-gradient">Prosario Outbound OS</span>
          </h2>
          <p className="auth-subheadline">
            We are onboarding alpha teams in batches to ensure high deliverability and hands-on support.
          </p>

          <ul className="auth-features">
            {ALPHA_HIGHLIGHTS.map((item) => (
              <li key={item} className="auth-feature-item">
                <div className="auth-feature-icon"><Sparkles size={13} /></div>
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="auth-testimonial">
          <p className="auth-testimonial-quote">
            Applications are reviewed by the Prosario team. Approved teams receive a single-use invitation link to activate their workspace.
          </p>
        </div>
      </div>

      {/* Right panel */}
      <div className="auth-right">
        <Link to="/" className="auth-logo auth-logo-mobile">
          <div className="auth-logo-icon">P</div>
          <span className="auth-logo-text">Prosario</span>
        </Link>

        <div className="auth-card animate-fade-up">
          <div className="flex items-center gap-2 mb-5 p-1 rounded-xl bg-black/5 dark:bg-white/5 border border-black/10 dark:border-white/10">
            <button
              type="button"
              onClick={() => setMode('apply')}
              className={`flex-1 py-2 px-3 rounded-lg text-xs font-semibold transition-all ${
                mode === 'apply'
                  ? 'bg-indigo-600 text-white shadow-sm'
                  : 'text-ink-600 hover:text-ink-900'
              }`}
            >
              Request Access
            </button>
            <button
              type="button"
              onClick={() => setMode('status')}
              className={`flex-1 py-2 px-3 rounded-lg text-xs font-semibold transition-all ${
                mode === 'status'
                  ? 'bg-indigo-600 text-white shadow-sm'
                  : 'text-ink-600 hover:text-ink-900'
              }`}
            >
              Check Status
            </button>
          </div>

          {mode === 'apply' ? (
            submittedApp ? (
              <div className="text-center py-4 space-y-4">
                <div className="mx-auto w-12 h-12 rounded-2xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-500">
                  <CheckCircle size={24} />
                </div>
                <div>
                  <h1 className="auth-card-title">Request received</h1>
                  <p className="auth-card-subtitle mt-2">
                    {submittedApp.message || 'Your early access request is pending review.'}
                  </p>
                </div>
                <div className="rounded-xl border border-black/10 dark:border-white/10 bg-black/5 dark:bg-white/5 p-3.5 text-left text-xs space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-ink-500">Status</span>
                    <span className="inline-flex items-center gap-1 font-semibold text-amber-500 capitalize">
                      <Clock size={12} />
                      {submittedApp.status}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-ink-500">Application ID</span>
                    <span className="font-mono text-[11px] text-ink-700">{submittedApp.id}</span>
                  </div>
                  {submittedApp.status_token && (
                    <div className="pt-1.5 border-t border-black/10 dark:border-white/10">
                      <span className="text-ink-500 block mb-1">Save this Status Token to check progress:</span>
                      <code className="block font-mono text-[11px] text-indigo-600 dark:text-indigo-300 break-all select-all">
                        {submittedApp.status_token}
                      </code>
                    </div>
                  )}
                </div>
                <div className="flex flex-col gap-2 pt-2">
                  <button
                    type="button"
                    onClick={() => {
                      setStatusToken(submittedApp.status_token || '')
                      setMode('status')
                    }}
                    className="auth-submit"
                  >
                    <span>Check Application Status</span>
                    <ArrowRight size={15} />
                  </button>
                  <Link to="/login" className="text-xs font-semibold text-indigo-500 hover:text-indigo-400 py-1">
                    Already have an account? Sign in
                  </Link>
                </div>
              </div>
            ) : (
              <>
                <div className="auth-card-header">
                  <h1 className="auth-card-title">Request early access</h1>
                  <p className="auth-card-subtitle">Tell us about your team and outreach workflow</p>
                </div>

                {error && (
                  <div className="auth-error">
                    <AlertCircle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
                    <span>{error}</span>
                  </div>
                )}

                <form onSubmit={handleApply} className="auth-form">
                  <div className="auth-field">
                    <label className="auth-label" htmlFor="ea-fullname">Full name *</label>
                    <div className="auth-input-wrap">
                      <UserIcon size={15} className="auth-input-icon" />
                      <input
                        id="ea-fullname"
                        type="text"
                        required
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        placeholder="Alex Morgan"
                        className="auth-input"
                      />
                    </div>
                  </div>

                  <div className="auth-field">
                    <label className="auth-label" htmlFor="ea-email">Work email *</label>
                    <div className="auth-input-wrap">
                      <Mail size={15} className="auth-input-icon" />
                      <input
                        id="ea-email"
                        type="email"
                        required
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        placeholder="alex@company.com"
                        className="auth-input"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div className="auth-field">
                      <label className="auth-label" htmlFor="ea-company">Company</label>
                      <div className="auth-input-wrap">
                        <Building2 size={15} className="auth-input-icon" />
                        <input
                          id="ea-company"
                          type="text"
                          value={companyName}
                          onChange={(e) => setCompanyName(e.target.value)}
                          placeholder="Acme Corp"
                          className="auth-input"
                        />
                      </div>
                    </div>

                    <div className="auth-field">
                      <label className="auth-label" htmlFor="ea-role">Role</label>
                      <div className="auth-input-wrap">
                        <Briefcase size={15} className="auth-input-icon" />
                        <input
                          id="ea-role"
                          type="text"
                          value={role}
                          onChange={(e) => setRole(e.target.value)}
                          placeholder="Head of Growth"
                          className="auth-input"
                        />
                      </div>
                    </div>
                  </div>

                  <div className="auth-field">
                    <label className="auth-label" htmlFor="ea-usecase">Use case</label>
                    <div className="relative">
                      <MessageSquare size={15} className="absolute left-3 top-3 text-ink-400 pointer-events-none" />
                      <textarea
                        id="ea-usecase"
                        rows={3}
                        maxLength={2000}
                        value={useCase}
                        onChange={(e) => setUseCase(e.target.value)}
                        placeholder="Briefly describe your target audience and outreach goals..."
                        className="auth-input pl-9 py-2.5 resize-none"
                      />
                    </div>
                  </div>

                  <button type="submit" disabled={loading} className="auth-submit">
                    {loading ? (
                      <>
                        <div className="auth-spinner" />
                        <span>Submitting…</span>
                      </>
                    ) : (
                      <>
                        <span>Submit Request</span>
                        <ArrowRight size={15} />
                      </>
                    )}
                  </button>
                </form>
              </>
            )
          ) : (
            <>
              <div className="auth-card-header">
                <h1 className="auth-card-title">Check application status</h1>
                <p className="auth-card-subtitle">Enter the status verification token shown when you applied</p>
              </div>

              {statusError && (
                <div className="auth-error">
                  <AlertCircle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>{statusError}</span>
                </div>
              )}

              <form onSubmit={handleStatusCheck} className="auth-form">
                <div className="auth-field">
                  <label className="auth-label" htmlFor="ea-status-token">Status token</label>
                  <div className="auth-input-wrap">
                    <Search size={15} className="auth-input-icon" />
                    <input
                      id="ea-status-token"
                      type="text"
                      required
                      value={statusToken}
                      onChange={(e) => setStatusToken(e.target.value)}
                      placeholder="Paste your status verification token"
                      className="auth-input font-mono text-xs"
                    />
                  </div>
                </div>

                <button type="submit" disabled={statusLoading} className="auth-submit">
                  {statusLoading ? (
                    <>
                      <div className="auth-spinner" />
                      <span>Checking…</span>
                    </>
                  ) : (
                    <>
                      <span>Check Status</span>
                      <ArrowRight size={15} />
                    </>
                  )}
                </button>
              </form>

              {statusResult && (
                <div className="mt-4 rounded-xl border border-black/10 dark:border-white/10 bg-black/5 dark:bg-white/5 p-3.5 text-xs space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-ink-500">Current status</span>
                    <span className="font-bold uppercase tracking-wide text-indigo-500">
                      {statusResult.status}
                    </span>
                  </div>
                  <p className="text-ink-700 leading-relaxed">{statusResult.message}</p>
                </div>
              )}
            </>
          )}

          <div className="mt-5 pt-4 border-t border-black/10 dark:border-white/10 flex flex-wrap items-center justify-between gap-2 text-xs text-ink-500">
            <Link to="/accept-invite" className="hover:text-indigo-500 font-medium">
              Have an invite token?
            </Link>
            <Link to="/login" className="hover:text-indigo-500 font-semibold">
              Sign in →
            </Link>
          </div>

          <div className="auth-security-note mt-4">
            <Shield size={12} />
            <span>Protected by Prosario controlled alpha onboarding</span>
          </div>
        </div>
      </div>
    </div>
  )
}
