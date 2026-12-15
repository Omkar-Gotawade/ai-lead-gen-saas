import './AuthGlass.css'
import ThemeToggle from '../components/ui/ThemeToggle'
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { pathAfterAuth } from '../api/onboarding'
import PasswordInput from '../components/ui/PasswordInput'
import { KeyRound, ArrowRight, AlertCircle, Shield, Check } from 'lucide-react'

export default function AcceptInvite() {
  const [searchParams] = useSearchParams()
  const [token, setToken] = useState(searchParams.get('token') || '')
  const [password, setPassword] = useState('')
  const [passwordConfirm, setPasswordConfirm] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const { acceptInvite } = useAuth()
  const navigate = useNavigate()

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')

    if (!token.trim()) {
      setError('Invitation token is required.')
      return
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters.')
      return
    }
    if (password !== passwordConfirm) {
      setError('Passwords do not match.')
      return
    }

    setLoading(true)
    try {
      await acceptInvite(token.trim(), password, passwordConfirm)
      navigate(await pathAfterAuth())
    } catch (err) {
      setError(err.response?.data?.detail || 'Invalid or expired invitation token.')
    } finally {
      setLoading(false)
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

      <div className="auth-left">
        <Link to="/" className="auth-logo">
          <div className="auth-logo-icon">P</div>
          <span className="auth-logo-text">Prosario</span>
        </Link>

        <div className="auth-hero">
          <div className="auth-badge">
            <span className="auth-badge-dot" />
            Early Access Invitation
          </div>
          <h2 className="auth-headline">
            Activate your<br />
            <span className="auth-headline-gradient">Prosario workspace</span>
          </h2>
          <p className="auth-subheadline">
            Set your password to activate your invited alpha account. Invitation links are single-use.
          </p>
          <ul className="auth-features">
            <li className="auth-feature-item">
              <div className="auth-feature-icon"><Check size={13} /></div>
              <span>Instant workspace and quota provisioning</span>
            </li>
            <li className="auth-feature-item">
              <div className="auth-feature-icon"><Check size={13} /></div>
              <span>Guided campaign studio &amp; preflight checks</span>
            </li>
          </ul>
        </div>
      </div>

      <div className="auth-right">
        <Link to="/" className="auth-logo auth-logo-mobile">
          <div className="auth-logo-icon">P</div>
          <span className="auth-logo-text">Prosario</span>
        </Link>

        <div className="auth-card animate-fade-up">
          <div className="auth-card-header">
            <h1 className="auth-card-title">Accept invitation</h1>
            <p className="auth-card-subtitle">Choose a password to finish activating your account</p>
          </div>

          {error && (
            <div className="auth-error">
              <AlertCircle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="auth-form">
            <div className="auth-field">
              <label className="auth-label" htmlFor="invite-token">Invitation token</label>
              <div className="auth-input-wrap">
                <KeyRound size={15} className="auth-input-icon" />
                <input
                  id="invite-token"
                  type="text"
                  required
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  placeholder="Paste your invitation token"
                  className="auth-input font-mono text-xs"
                />
              </div>
            </div>

            <div className="auth-field">
              <label className="auth-label" htmlFor="invite-password">Password</label>
              <PasswordInput
                id="invite-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={8}
                placeholder="At least 8 characters"
                autoComplete="new-password"
              />
            </div>

            <div className="auth-field">
              <label className="auth-label" htmlFor="invite-password-confirm">Confirm password</label>
              <PasswordInput
                id="invite-password-confirm"
                value={passwordConfirm}
                onChange={(e) => setPasswordConfirm(e.target.value)}
                required
                minLength={8}
                placeholder="Re-enter your password"
                autoComplete="new-password"
              />
            </div>

            <button type="submit" disabled={loading} className="auth-submit">
              {loading ? (
                <>
                  <div className="auth-spinner" />
                  <span>Activating…</span>
                </>
              ) : (
                <>
                  <span>Activate Account</span>
                  <ArrowRight size={15} />
                </>
              )}
            </button>
          </form>

          <div className="mt-5 pt-4 border-t border-black/10 dark:border-white/10 flex items-center justify-between text-xs text-ink-500">
            <Link to="/request-access" className="hover:text-indigo-500 font-medium">
              Need an invite? Request access
            </Link>
            <Link to="/login" className="hover:text-indigo-500 font-semibold">
              Sign in →
            </Link>
          </div>

          <div className="auth-security-note mt-4">
            <Shield size={12} />
            <span>Single-use encrypted invitation verification</span>
          </div>
        </div>
      </div>
    </div>
  )
}
