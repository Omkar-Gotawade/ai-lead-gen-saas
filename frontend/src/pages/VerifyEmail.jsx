import './AuthGlass.css'
import ThemeToggle from '../components/ui/ThemeToggle'
import { useState, useEffect, useRef } from 'react'
import { useNavigate, useSearchParams, Link } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { authAPI } from '../api'
import { pathAfterAuth } from '../api/onboarding'
import { Mail, CheckCircle, AlertCircle, ArrowRight, RefreshCw, Shield, Sparkles } from 'lucide-react'

export default function VerifyEmail() {
  const [searchParams] = useSearchParams()
  const tokenFromUrl = searchParams.get('token') || ''
  const emailFromUrl = searchParams.get('email') || ''

  const [email, setEmail] = useState(emailFromUrl)
  const [code, setCode] = useState('')
  const [loading, setLoading] = useState(false)
  const [autoVerifying, setAutoVerifying] = useState(Boolean(tokenFromUrl))
  const [verified, setVerified] = useState(false)
  const [error, setError] = useState('')
  const [successMsg, setSuccessMsg] = useState('')
  const [resending, setResending] = useState(false)
  const [countdown, setCountdown] = useState(0)

  const { verifyEmail } = useAuth()
  const navigate = useNavigate()
  const autoVerifyAttempted = useRef(false)

  // Countdown timer for resending
  useEffect(() => {
    if (countdown <= 0) return
    const timer = setInterval(() => {
      setCountdown((prev) => prev - 1)
    }, 1000)
    return () => clearInterval(timer)
  }, [countdown])

  // Automatic verification if URL contains token
  useEffect(() => {
    if (!tokenFromUrl || autoVerifyAttempted.current) return
    autoVerifyAttempted.current = true

    const doAutoVerify = async () => {
      setAutoVerifying(true)
      setError('')
      try {
        await verifyEmail({ token: tokenFromUrl, email: emailFromUrl || undefined })
        setVerified(true)
        setSuccessMsg('Email verified successfully! Redirecting you to your dashboard...')
        setTimeout(async () => {
          navigate(await pathAfterAuth())
        }, 2200)
      } catch (err) {
        setError(
          err.response?.data?.detail ||
          'Verification link has expired or is invalid. You can enter your 6-digit code or request a new link below.'
        )
      } finally {
        setAutoVerifying(false)
      }
    }

    doAutoVerify()
  }, [tokenFromUrl, emailFromUrl, verifyEmail, navigate])

  const handleManualVerify = async (e) => {
    e.preventDefault()
    setError('')
    setSuccessMsg('')

    const cleanCode = code.trim().replace(/\D/g, '')
    if (cleanCode.length !== 6) {
      setError('Please enter a complete 6-digit verification code.')
      return
    }

    setLoading(true)
    try {
      await verifyEmail({
        code: cleanCode,
        email: email ? email.trim() : undefined,
      })
      setVerified(true)
      setSuccessMsg('Verification successful! Logging you in...')
      setTimeout(async () => {
        navigate(await pathAfterAuth())
      }, 1800)
    } catch (err) {
      setError(err.response?.data?.detail || 'Invalid or expired code. Please try again.')
    } finally {
      setLoading(false)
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
      {/* Background Orbs */}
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
            Account Security
          </div>
          <h2 className="auth-headline">
            One quick step<br />
            <span className="auth-headline-gradient">to protect your workspace</span>
          </h2>
          <p className="auth-hero-desc">
            Email verification ensures maximum deliverability, prevents unauthorized access, and secures your outbound sales pipeline.
          </p>

          <div style={{ marginTop: '2rem', display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
              <div className="auth-feature-icon" style={{ flexShrink: 0 }}>
                <Sparkles size={14} />
              </div>
              <span style={{ fontSize: '0.88rem', color: '#334155' }}>
                Instant access to 50M+ verified leads upon verification
              </span>
            </div>
            <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
              <div className="auth-feature-icon" style={{ flexShrink: 0 }}>
                <Shield size={14} />
              </div>
              <span style={{ fontSize: '0.88rem', color: '#334155' }}>
                Full SOC 2 compliance and enterprise data protection
              </span>
            </div>
          </div>
        </div>

        <div className="auth-testimonial">
          <p className="auth-testimonial-quote">
            "Verification was seamless. Our sales reps were building personalized outreach lists in minutes."
          </p>
          <p className="auth-testimonial-author">— Michael B., Head of RevOps</p>
        </div>
      </div>

      {/* Right panel */}
      <div className="auth-right">
        <div className="auth-logo auth-logo-mobile">
          <div className="auth-logo-icon">P</div>
          <span className="auth-logo-text">Prosario</span>
        </div>

        <div className="auth-card animate-fade-up">
          {/* Card Header */}
          <div className="auth-card-header" style={{ textAlign: 'center' }}>
            <div
              style={{
                width: 56,
                height: 56,
                borderRadius: '50%',
                background: verified ? 'rgba(34, 197, 94, 0.12)' : 'rgba(99, 91, 255, 0.1)',
                color: verified ? '#16a34a' : '#635bff',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                margin: '0 auto 1rem',
                transition: 'all 0.3s ease',
              }}
            >
              {verified ? <CheckCircle size={30} /> : <Mail size={26} />}
            </div>

            <h1 className="auth-card-title">
              {verified ? 'Email Verified!' : 'Verify your email'}
            </h1>
            <p className="auth-card-subtitle">
              {verified
                ? 'Your account has been successfully verified'
                : 'Confirm your email address to access your dashboard'}
            </p>
          </div>

          {/* User Email Pill */}
          {email && (
            <div style={{ display: 'flex', justifyContent: 'center' }}>
              <span className="auth-email-badge">
                <Mail size={13} />
                <span>{email}</span>
              </span>
            </div>
          )}

          {/* Feedback banners */}
          {error && (
            <div className="auth-error">
              <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
              <span>{error}</span>
            </div>
          )}

          {successMsg && (
            <div className="auth-success">
              <CheckCircle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
              <span>{successMsg}</span>
            </div>
          )}

          {/* Auto-verifying state */}
          {autoVerifying && (
            <div style={{ textAlign: 'center', padding: '1.5rem 0' }}>
              <svg className="auth-spinner" style={{ width: 28, height: 28, margin: '0 auto 1rem', color: '#635bff' }} viewBox="0 0 24 24" fill="none">
                <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z" />
              </svg>
              <p style={{ fontSize: '0.9rem', color: 'var(--text-secondary, #475569)' }}>
                Validating your 1-click verification link...
              </p>
            </div>
          )}

          {/* Verified state action button */}
          {verified && (
            <div style={{ marginTop: '1rem' }}>
              <button
                type="button"
                onClick={() => navigate('/dashboard')}
                className="auth-submit"
                style={{ background: '#16a34a' }}
              >
                Go to Dashboard <ArrowRight size={16} />
              </button>
            </div>
          )}

          {/* Manual Code Input Form (when not yet verified and not auto-verifying) */}
          {!verified && !autoVerifying && (
            <form onSubmit={handleManualVerify} className="auth-form">
              {/* Optional Email if not provided via query param */}
              {!emailFromUrl && (
                <div className="auth-field">
                  <label className="auth-label">Account Email</label>
                  <div className="auth-input-wrap">
                    <Mail size={15} className="auth-input-icon" />
                    <input
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      required
                      placeholder="you@company.com"
                      className="auth-input"
                    />
                  </div>
                </div>
              )}

              <div className="auth-field">
                <label className="auth-label">6-Digit Verification Code</label>
                <input
                  type="text"
                  maxLength={6}
                  value={code}
                  onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
                  placeholder="123456"
                  required
                  autoFocus
                  className="auth-input auth-code-input"
                  autoComplete="one-time-code"
                />
                <p style={{ fontSize: '0.74rem', color: '#64748b', marginTop: '0.4rem', textAlign: 'center' }}>
                  Check your inbox for the 6-digit code or click the link in the email.
                </p>
              </div>

              <button type="submit" disabled={loading || code.trim().length !== 6} className="auth-submit">
                {loading ? (
                  <svg className="auth-spinner" viewBox="0 0 24 24" fill="none">
                    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                    <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z" />
                  </svg>
                ) : (
                  <>Verify & Continue <ArrowRight size={16} /></>
                )}
              </button>
            </form>
          )}

          {/* Resend actions & footer */}
          {!verified && (
            <div className="auth-resend-wrap">
              <button
                type="button"
                onClick={handleResend}
                disabled={!email || countdown > 0 || resending}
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
          )}

          <p className="auth-switch">
            Back to{' '}
            <Link to="/login" className="auth-switch-link">Sign in</Link>
            {' · '}
            <Link to="/signup" className="auth-switch-link">Create another account</Link>
          </p>

          <div className="auth-security">
            <Shield size={12} /><span>256-bit encryption · SOC 2 compliant</span>
          </div>
        </div>
      </div>
    </div>
  )
}
