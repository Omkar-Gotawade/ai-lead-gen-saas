import './AuthGlass.css'
import ThemeToggle from '../components/ui/ThemeToggle'
import { useState, useEffect } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { authAPI } from '../api'
import { pathAfterAuth } from '../api/onboarding'
import { Mail, User as UserIcon, ArrowRight, Shield, Check, CheckCircle, RefreshCw, AlertCircle } from 'lucide-react'
import PasswordInput from '../components/ui/PasswordInput'

const PERKS = [
  '14-day free trial, no credit card required',
  'AI-powered email personalization included',
  'Cancel anytime, no questions asked',
]

export default function Signup() {
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [step, setStep] = useState('form') // 'form' | 'verify'
  const [verificationCode, setVerificationCode] = useState('')
  const [error, setError] = useState('')
  const [successMsg, setSuccessMsg] = useState('')
  const [loading, setLoading] = useState(false)
  const [verifyLoading, setVerifyLoading] = useState(false)
  const [resending, setResending] = useState(false)
  const [countdown, setCountdown] = useState(0)
  const [earlyAccessOnly, setEarlyAccessOnly] = useState(false)

  const { signup, verifyEmail } = useAuth()
  const navigate = useNavigate()

  useEffect(() => {
    authAPI
      .getRegistrationConfig()
      .then((res) => {
        const cfg = res.data || {}
        if (cfg.early_access_only || cfg.open_registration_enabled === false) {
          setEarlyAccessOnly(true)
        }
      })
      .catch(() => {})
  }, [])

  useEffect(() => {
    if (countdown <= 0) return
    const timer = setInterval(() => {
      setCountdown((prev) => prev - 1)
    }, 1000)
    return () => clearInterval(timer)
  }, [countdown])

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setSuccessMsg('')
    if (password !== confirmPassword) { setError('Passwords do not match'); return }
    if (password.length < 8) { setError('Password must be at least 8 characters'); return }

    setLoading(true)
    try {
      const res = await signup(email.trim(), password, fullName.trim() || undefined)
      // Check if email verification is required
      if (res.data?.is_verified === false) {
        setStep('verify')
        setCountdown(60)
        setSuccessMsg('Account created! We sent a 6-digit code to your email.')
      } else {
        // Direct login if verification not required
        navigate('/login?tutorial=1')
      }
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to create account')
    } finally {
      setLoading(false)
    }
  }

  const handleVerifyCode = async (e) => {
    e.preventDefault()
    setError('')
    setSuccessMsg('')

    const cleanCode = verificationCode.trim().replace(/\D/g, '')
    if (cleanCode.length !== 6) {
      setError('Please enter the 6-digit code sent to your email.')
      return
    }

    setVerifyLoading(true)
    try {
      await verifyEmail({
        code: cleanCode,
        email: email.trim(),
      })
      setSuccessMsg('Email verified! Redirecting to your workspace...')
      setTimeout(async () => {
        navigate(await pathAfterAuth())
      }, 1500)
    } catch (err) {
      setError(err.response?.data?.detail || 'Invalid or expired verification code.')
    } finally {
      setVerifyLoading(false)
    }
  }

  const handleResend = async () => {
    if (!email || countdown > 0 || resending) return
    setError('')
    setSuccessMsg('')
    setResending(true)

    try {
      const res = await authAPI.resendVerification(email.trim())
      setSuccessMsg(res.data?.message || 'Verification email resent! Please check your inbox.')
      setCountdown(60)
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to resend verification email.')
    } finally {
      setResending(false)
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
        <div className="auth-logo">
          <div className="auth-logo-icon">P</div>
          <span className="auth-logo-text">Prosario</span>
        </div>

        <div className="auth-hero">
          <div className="auth-badge">
            <span className="auth-badge-dot" />
            Free for 14 days
          </div>
          <h2 className="auth-headline">
            Start closing more<br />
            <span className="auth-headline-gradient">deals today</span>
          </h2>
          <p className="auth-subheadline">
            Join 500+ B2B teams using Prosario to automate outreach, discover leads, and convert at scale.
          </p>

          <ul className="auth-features">
            {PERKS.map((p) => (
              <li key={p} className="auth-feature-item">
                <div className="auth-feature-icon"><Check size={13} /></div>
                <span>{p}</span>
              </li>
            ))}
          </ul>

          <div className="auth-stats">
            {[['500+', 'Teams onboarded'], ['50M+', 'Leads discovered'], ['3 wks', 'Avg. time to ROI']].map(([v, l]) => (
              <div key={l} className="auth-stat">
                <p className="auth-stat-val">{v}</p>
                <p className="auth-stat-lab">{l}</p>
              </div>
            ))}
          </div>
        </div>

        <div className="auth-testimonial">
          <div className="auth-avatar-row">
            {['J', 'S', 'R'].map((l, i) => (
              <div key={i} className="auth-avatar" style={{ marginLeft: i ? '-8px' : 0 }}>{l}</div>
            ))}
            <span className="auth-avatar-text">500+ happy teams</span>
          </div>
          <p className="auth-testimonial-quote">
            "Set up in 10 minutes, booked 5 meetings in the first week. Absolutely game-changing."
          </p>
          <p className="auth-testimonial-author">— James T., VP Sales at Nexora</p>
        </div>
      </div>

      {/* Right panel */}
      <div className="auth-right">
        <div className="auth-logo auth-logo-mobile">
          <div className="auth-logo-icon">P</div>
          <span className="auth-logo-text">Prosario</span>
        </div>

        <div className="auth-card animate-fade-up">
          {earlyAccessOnly ? (
            <div className="space-y-5 py-2">
              <div className="auth-card-header">
                <h1 className="auth-card-title">Early access required</h1>
                <p className="auth-card-subtitle">
                  Prosario is currently in controlled alpha. Request access or activate an existing invitation link.
                </p>
              </div>
              <div className="flex flex-col gap-2.5">
                <Link to="/request-access" className="auth-submit">
                  <span>Request Early Access</span>
                  <ArrowRight size={15} />
                </Link>
                <Link
                  to="/accept-invite"
                  className="w-full py-2.5 px-4 rounded-xl border border-black/15 dark:border-white/15 text-center text-xs font-semibold text-ink-700 hover:bg-black/5 dark:hover:bg-white/5 transition-colors"
                >
                  Have an invite token? Activate account
                </Link>
              </div>
              <div className="pt-3 border-t border-black/10 dark:border-white/10 text-center text-xs text-ink-500">
                Already have an account?{' '}
                <Link to="/login" className="font-semibold text-indigo-500 hover:text-indigo-400">
                  Sign in
                </Link>
              </div>
            </div>
          ) : step === 'form' ? (
            <>
              <div className="auth-card-header">
                <h1 className="auth-card-title">Create your account</h1>
                <p className="auth-card-subtitle">Start your 14-day free trial — no card needed</p>
              </div>

              {error && (
                <div className="auth-error">
                  <AlertCircle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>{error}</span>
                </div>
              )}

              <form onSubmit={handleSubmit} className="auth-form">
                <div className="auth-field">
                  <label className="auth-label">Full name</label>
                  <div className="auth-input-wrap">
                    <UserIcon size={15} className="auth-input-icon" />
                    <input
                      type="text"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      autoComplete="name"
                      placeholder="Alex Morgan"
                      className="auth-input"
                    />
                  </div>
                </div>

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

                <PasswordInput
                  label="Password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  autoComplete="new-password"
                  placeholder="Min. 8 characters"
                />

                <PasswordInput
                  label="Confirm password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  required
                  autoComplete="new-password"
                  placeholder="••••••••"
                />

                <button type="submit" disabled={loading} className="auth-submit">
                  {loading ? (
                    <svg className="auth-spinner" viewBox="0 0 24 24" fill="none">
                      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z" />
                    </svg>
                  ) : (<>Create free account <ArrowRight size={16} /></>)}
                </button>
              </form>

              <p style={{ fontSize: '0.7rem', color: '#64748b', textAlign: 'center', marginTop: '0.75rem', lineHeight: 1.5 }}>
                By signing up you agree to the Prosario Alpha Terms &amp; Privacy Notice.
              </p>

              <p className="auth-switch">
                Already have an account?{' '}
                <Link to="/login" className="auth-switch-link">Sign in</Link>
              </p>
            </>
          ) : (
            /* Step: Verification Code */
            <>
              <div className="auth-card-header" style={{ textAlign: 'center' }}>
                <div
                  style={{
                    width: 52,
                    height: 52,
                    borderRadius: '50%',
                    background: 'rgba(99, 91, 255, 0.1)',
                    color: '#635bff',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    margin: '0 auto 0.75rem',
                  }}
                >
                  <Mail size={24} />
                </div>
                <h1 className="auth-card-title">Check your email</h1>
                <p className="auth-card-subtitle">
                  We've sent a 6-digit confirmation code and a verification link to:
                </p>
              </div>

              <div style={{ display: 'flex', justifyContent: 'center' }}>
                <span className="auth-email-badge">
                  <Mail size={13} />
                  <span>{email}</span>
                </span>
              </div>

              {error && (
                <div className="auth-error">
                  <AlertCircle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>{error}</span>
                </div>
              )}

              {successMsg && (
                <div className="auth-success">
                  <CheckCircle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>{successMsg}</span>
                </div>
              )}

              <form onSubmit={handleVerifyCode} className="auth-form">
                <div className="auth-field">
                  <label className="auth-label">Enter 6-digit code</label>
                  <input
                    type="text"
                    maxLength={6}
                    value={verificationCode}
                    onChange={(e) => setVerificationCode(e.target.value.replace(/\D/g, ''))}
                    placeholder="123456"
                    required
                    autoFocus
                    className="auth-input auth-code-input"
                    autoComplete="one-time-code"
                  />
                  <p style={{ fontSize: '0.73rem', color: '#64748b', marginTop: '0.35rem', textAlign: 'center' }}>
                    Tip: You can also click the 1-click link in your verification email.
                  </p>
                </div>

                <button
                  type="submit"
                  disabled={verifyLoading || verificationCode.trim().length !== 6}
                  className="auth-submit"
                >
                  {verifyLoading ? (
                    <svg className="auth-spinner" viewBox="0 0 24 24" fill="none">
                      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z" />
                    </svg>
                  ) : (
                    <>Verify & Activate Account <ArrowRight size={16} /></>
                  )}
                </button>
              </form>

              <div className="auth-resend-wrap">
                <button
                  type="button"
                  onClick={handleResend}
                  disabled={countdown > 0 || resending}
                  className="auth-resend-btn"
                >
                  <RefreshCw size={13} className={resending ? 'animate-spin' : ''} />
                  {countdown > 0
                    ? `Resend email in ${countdown}s`
                    : resending
                      ? 'Sending...'
                      : "Didn't receive email? Resend code"}
                </button>
              </div>

              <p className="auth-switch">
                Wrong email address?{' '}
                <button
                  type="button"
                  onClick={() => { setStep('form'); setError(''); setSuccessMsg('') }}
                  style={{ background: 'none', border: 'none', color: '#635bff', fontWeight: 600, cursor: 'pointer', padding: 0 }}
                >
                  Go back
                </button>
              </p>
            </>
          )}

          <div className="auth-security">
            <Shield size={12} /><span>256-bit encryption · SOC 2 compliant</span>
          </div>
        </div>
      </div>
    </div>
  )
}
