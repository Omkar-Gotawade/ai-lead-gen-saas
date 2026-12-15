import './AuthGlass.css'
import ThemeToggle from '../components/ui/ThemeToggle'
import { useState, useEffect } from 'react'
import { useNavigate, Link, useSearchParams } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { authAPI } from '../api'
import { pathAfterAuth } from '../api/onboarding'
import { Mail, ArrowRight, Shield, Zap, TrendingUp, Users, RefreshCw } from 'lucide-react'
import PasswordInput from '../components/ui/PasswordInput'

const FEATURES = [
  { icon: Zap, text: 'AI-powered lead discovery across 50M+ contacts' },
  { icon: TrendingUp, text: 'Automated multi-step email sequences' },
  { icon: Mail, text: 'Real-time deliverability monitoring' },
  { icon: Shield, text: 'Smart personalization with Gemini AI' },
]

const STATS = [
  { val: '10×', lab: 'Faster outreach' },
  { val: '50M+', lab: 'Contacts indexed' },
  { val: '99.9%', lab: 'Uptime SLA' },
]

export default function Login() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [isUnverified, setIsUnverified] = useState(false)
  const [resending, setResending] = useState(false)
  const [resendSuccess, setResendSuccess] = useState('')
  const [resendCountdown, setResendCountdown] = useState(0)
  const [loading, setLoading] = useState(false)
  const { login } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const showTutorialNote = searchParams.get('tutorial') === '1'

  useEffect(() => {
    if (resendCountdown <= 0) return
    const timer = setInterval(() => {
      setResendCountdown((prev) => prev - 1)
    }, 1000)
    return () => clearInterval(timer)
  }, [resendCountdown])

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setIsUnverified(false)
    setResendSuccess('')
    setLoading(true)
    try {
      await login(email, password)
      navigate(await pathAfterAuth())
    } catch (err) {
      const detail = err.response?.data?.detail || 'Invalid email or password'
      setError(detail)
      if (err.response?.status === 403 || detail.toLowerCase().includes('not verified')) {
        setIsUnverified(true)
      }
    } finally {
      setLoading(false)
    }
  }

  const handleResend = async () => {
    if (!email || resendCountdown > 0 || resending) return
    setError('')
    setResending(true)
    try {
      const res = await authAPI.resendVerification(email.trim())
      setResendSuccess(res.data?.message || 'Verification email resent!')
      setResendCountdown(60)
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to resend verification email.')
    } finally {
      setResending(false)
    }
  }

  return (
    <div className="auth-shell auth-glass">
      <ThemeToggle className="auth-theme-toggle" />
      {/* ── Animated background ── */}
      <div className="auth-bg">
        <div className="auth-orb auth-orb-1" />
        <div className="auth-orb auth-orb-2" />
        <div className="auth-orb auth-orb-3" />
        <div className="auth-grid" />
      </div>

      {/* ── Left panel ── */}
      <div className="auth-left">
        {/* Logo */}
        <div className="auth-logo">
          <div className="auth-logo-icon">P</div>
          <span className="auth-logo-text">Prosario</span>
        </div>

        {/* Hero copy */}
        <div className="auth-hero">
          <div className="auth-badge">
            <span className="auth-badge-dot" />
            Trusted by 500+ B2B teams
          </div>
          <h2 className="auth-headline">
            Grow your pipeline<br />
            <span className="auth-headline-gradient">with AI automation</span>
          </h2>
          <p className="auth-hero-desc">
            The smartest outreach platform for B2B teams — discover, engage, and convert leads at scale.
          </p>

          {/* Feature list */}
          <ul className="auth-features">
            {FEATURES.map(({ icon: Icon, text }) => (
              <li key={text} className="auth-feature-item">
                <div className="auth-feature-icon">
                  <Icon size={13} />
                </div>
                <span>{text}</span>
              </li>
            ))}
          </ul>

          {/* Stats row */}
          <div className="auth-stats">
            {STATS.map(({ val, lab }) => (
              <div key={lab} className="auth-stat">
                <p className="auth-stat-val">{val}</p>
                <p className="auth-stat-lab">{lab}</p>
              </div>
            ))}
          </div>
        </div>

        {/* Testimonial */}
        <div className="auth-testimonial">
          <div className="auth-avatar-row">
            {['O', 'A', 'M'].map((l, i) => (
              <div key={i} className="auth-avatar" style={{ marginLeft: i ? '-8px' : 0 }}>
                {l}
              </div>
            ))}
            <span className="auth-avatar-text">Join 500+ teams</span>
          </div>
          <p className="auth-testimonial-quote">
            "Prosario 10x'd our reply rates in 3 weeks. The AI personalization is incredible."
          </p>
          <p className="auth-testimonial-author">— Sarah K., Head of Growth at Acme Corp</p>
        </div>
      </div>

      {/* ── Right panel — form ── */}
      <div className="auth-right">
        {/* Mobile logo */}
        <div className="auth-logo auth-logo-mobile">
          <div className="auth-logo-icon">P</div>
          <span className="auth-logo-text">Prosario</span>
        </div>

        <div className="auth-card animate-fade-up">
          <div className="auth-card-header">
            <h1 className="auth-card-title">{showTutorialNote ? 'Account created' : 'Welcome back'}</h1>
            <p className="auth-card-subtitle">
              {showTutorialNote
                ? 'Sign in to open a short tutorial. It walks you through your first campaign and your first leads.'
                : 'Sign in to your account to continue'}
            </p>
          </div>

          {error && !isUnverified && (
            <div className="auth-error">
              <span>⚠</span>
              <span>{error}</span>
            </div>
          )}

          {isUnverified && (
            <div style={{
              background: 'rgba(239, 68, 68, 0.08)',
              border: '1px solid rgba(239, 68, 68, 0.25)',
              borderRadius: 12,
              padding: '1rem',
              marginBottom: '1.25rem',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: '#dc2626', fontWeight: 600, fontSize: '0.88rem', marginBottom: '0.4rem' }}>
                <Mail size={16} />
                <span>Email verification required</span>
              </div>
              <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary, #4b5563)', margin: '0 0 0.75rem', lineHeight: 1.45 }}>
                Please verify your email address to access your workspace. We sent a link and 6-digit code to your inbox.
              </p>

              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', alignItems: 'center' }}>
                <button
                  type="button"
                  onClick={handleResend}
                  disabled={resendCountdown > 0 || resending}
                  className="auth-resend-btn"
                  style={{
                    background: '#635bff',
                    color: '#ffffff',
                    padding: '0.4rem 0.75rem',
                    borderRadius: 6,
                    fontSize: '0.78rem',
                  }}
                >
                  <RefreshCw size={12} className={resending ? 'animate-spin' : ''} />
                  {resendCountdown > 0
                    ? `Resend in ${resendCountdown}s`
                    : resending
                      ? 'Sending...'
                      : 'Resend Verification'}
                </button>

                <button
                  type="button"
                  onClick={() => navigate(`/verify-email?email=${encodeURIComponent(email)}`)}
                  style={{
                    background: 'none',
                    border: '1px solid rgba(99, 91, 255, 0.3)',
                    color: '#635bff',
                    padding: '0.4rem 0.75rem',
                    borderRadius: 6,
                    fontSize: '0.78rem',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  Enter 6-digit code
                </button>
              </div>

              {resendSuccess && (
                <p style={{ fontSize: '0.75rem', color: '#16a34a', marginTop: '0.5rem', fontWeight: 500 }}>
                  ✓ {resendSuccess}
                </p>
              )}
            </div>
          )}

          <form onSubmit={handleSubmit} className="auth-form">
            {/* Email */}
            <div className="auth-field">
              <label className="auth-label">Email address</label>
              <div className="auth-input-wrap">
                <Mail size={15} className="auth-input-icon" />
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  autoComplete="email"
                  placeholder="you@company.com"
                  className="auth-input"
                />
              </div>
            </div>

            {/* Password */}
            <div className="auth-field">
              <div className="auth-label-row">
                <label className="auth-label" htmlFor="login-password">Password</label>
                <span className="auth-forgot text-xs text-ink-400" title="Password resets are handled by your workspace admin during alpha">
                  Alpha support via admin
                </span>
              </div>
              <PasswordInput
                id="login-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                autoComplete="current-password"
                placeholder="••••••••"
              />
            </div>

            {/* Submit */}
            <button
              type="submit"
              disabled={loading}
              className="auth-submit"
            >
              {loading ? (
                <svg className="auth-spinner" viewBox="0 0 24 24" fill="none">
                  <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                  <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z" />
                </svg>
              ) : (
                <>Sign in <ArrowRight size={16} /></>
              )}
            </button>
          </form>

          <p className="auth-switch">
            Don't have an account?{' '}
            <Link to="/signup" className="auth-switch-link">Create one free</Link>
          </p>

          <div className="auth-security">
            <Shield size={12} />
            <span>256-bit encryption · SOC 2 compliant</span>
          </div>
        </div>
      </div>
    </div>
  )
}
