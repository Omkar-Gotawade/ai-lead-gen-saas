import { Outlet, Link, useNavigate, useLocation } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import ThemeToggle from './ui/ThemeToggle'
import { useState, useEffect } from 'react'
import FeedbackWidget from './FeedbackWidget'
import CommandPalette from './CommandPalette'
import api from '../api'
import './LayoutSidebar.css'
import {
  ContactRound,
  Search,
  SendHorizontal,
  ChartNoAxesColumnIncreasing,
  ShieldCheck,
  Settings,
  SlidersHorizontal,
  LogOut,
  Menu,
  X,
  PanelsTopLeft,
  Mails,
  Radar,
  ChevronDown,
  Plus,
  Command,
  Bell,
  WalletCards,
  ExternalLink,
  Sparkles,
  ChevronRight,
  Activity,
  Gauge,
} from 'lucide-react'

/* ─── Navigation items ─────────────────────────────────────── */
const mainNav = [
  { name: 'Getting started', to: '/getting-started', icon: Sparkles },
  { name: 'Dashboard',      to: '/dashboard',      icon: PanelsTopLeft },
  { name: 'Leads',          to: '/leads',           icon: ContactRound },
  { name: 'Discover',       to: '/discover-leads',  icon: Radar },
  { name: 'Campaigns',      to: '/campaigns',       icon: SendHorizontal },
  { name: 'Deliverability', to: '/deliverability',  icon: ShieldCheck },
  { name: 'Mailboxes',      to: '/mailboxes',       icon: Mails },
  { name: 'Analytics',      to: '/metrics',         icon: ChartNoAxesColumnIncreasing },
  { name: 'Webhooks',       to: '/webhooks',        icon: Activity },
]

const bottomNav = [
  { name: 'Usage & Quotas', to: '/usage', icon: Gauge },
  { name: 'Pricing & Plans', to: '/pricing', icon: WalletCards },
  { name: 'Settings', to: '/settings', icon: SlidersHorizontal },
]

const adminNav = [
  { name: 'Admin Console', to: '/admin', icon: ShieldCheck },
]

const allNav = [...mainNav, ...bottomNav, ...adminNav]

function getPageTitle(pathname) {
  const match = allNav.find(
    (item) => pathname === item.to || pathname.startsWith(item.to + '/')
  )
  return match?.name ?? 'Dashboard'
}

/* ─── Nav Item ──────────────────────────────────────────────── */
function NavItem({ item, isActive, onClick }) {
  const Icon = item.icon
  return (
    <Link
      to={item.to}
      onClick={onClick}
      aria-current={isActive ? 'location' : undefined}
      className="app-sidebar-link relative flex items-center gap-2.5 rounded-xl px-2.5 py-1.5 text-[13px] font-medium select-none"
    >
      <span className="app-sidebar-icon flex h-7 w-7 shrink-0 items-center justify-center rounded-lg">
        <Icon aria-hidden="true" className="h-4 w-4" strokeWidth={1.8} />
      </span>

      <span className="truncate flex-1">{item.name}</span>

    </Link>
  )
}

/* ─── Sidebar ───────────────────────────────────────────────── */
function Sidebar({ onClose }) {
  const { logout, user } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [userMenuOpen, setUserMenuOpen] = useState(false)

  const isActive = (path) =>
    location.pathname === path || location.pathname.startsWith(path + '/')

  const handleLogout = () => {
    navigate('/')
    setTimeout(() => {
      logout()
    }, 10)
  }

  const initial = user?.full_name?.[0]?.toUpperCase() || user?.email?.[0]?.toUpperCase() || 'U'
  const displayName = user?.full_name || user?.email?.split('@')[0] || 'User'
  const email = user?.email || ''

  return (
    <aside
      className="app-sidebar sidebar-scroll flex h-full w-64 flex-col overflow-y-auto"
    >
      {/* Wordmark & Theme Toggle */}
      <div
        className="app-sidebar-header flex h-[64px] shrink-0 items-center justify-between px-4"
      >
        <Link to="/dashboard" className="flex flex-col">
          <span
            className="font-bold text-[16px] tracking-tight text-ink-900 leading-tight"
            style={{ fontFamily: 'Outfit, system-ui, sans-serif' }}
          >
            Prosario
          </span>
          <span className="app-sidebar-caption whitespace-nowrap text-[9px] font-semibold uppercase tracking-wide">
            Outbound OS
          </span>
        </Link>

        <div className="flex items-center gap-1">
          <ThemeToggle className="app-sidebar-control" />

          {onClose && (
            <button
              onClick={onClose}
              className="app-sidebar-control flex h-8 w-8 items-center justify-center rounded-xl"
              aria-label="Close navigation"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {/* Main nav */}
      <nav className="flex-1 px-3 pt-4 pb-2" aria-label="Main navigation">
        <p className="app-sidebar-caption mb-2 px-3 text-[10px] font-bold uppercase tracking-[0.14em]">
          Platform
        </p>
        <div className="space-y-1">
          {mainNav.map((item) => (
            <NavItem key={item.to} item={item} isActive={isActive(item.to)} onClick={onClose} />
          ))}
        </div>

        <div className="app-sidebar-divider mb-3 mt-3.5" />

        <p className="app-sidebar-caption mb-2 px-3 text-[10px] font-bold uppercase tracking-[0.14em]">
          Management
        </p>
        <div className="space-y-1">
          {bottomNav.map((item) => (
            <NavItem key={item.to} item={item} isActive={isActive(item.to)} onClick={onClose} />
          ))}
          {user?.role === 'admin' &&
            adminNav.map((item) => (
              <NavItem key={item.to} item={item} isActive={isActive(item.to)} onClick={onClose} />
            ))}
        </div>
      </nav>

      {/* User footer */}
      <div
        className="app-sidebar-divider shrink-0 px-3 pb-4 pt-2"
      >
        <div className="relative">
          <button
            onClick={() => setUserMenuOpen((v) => !v)}
            className="app-sidebar-profile flex w-full items-center gap-2.5 rounded-xl border px-2.5 py-2"
            aria-expanded={userMenuOpen}
            aria-label="User menu"
          >
            {/* Avatar */}
            <div
              className="app-sidebar-mark h-8 w-8 rounded-xl text-xs font-bold text-white"
            >
              {initial}
            </div>
            <div className="flex-1 text-left min-w-0">
              <p className="text-xs font-bold text-ink-900 truncate leading-tight">{displayName}</p>
              <p className="text-[10px] text-ink-500 truncate leading-tight">{email}</p>
            </div>
            <ChevronDown
              className={`w-3.5 h-3.5 shrink-0 transition-transform duration-150 text-ink-400 ${userMenuOpen ? 'rotate-180' : ''}`}
            />
          </button>

          {userMenuOpen && (
            <>
              <div className="fixed inset-0 z-10" onClick={() => setUserMenuOpen(false)} />
              <div
                className="absolute bottom-full left-0 right-0 mb-2 rounded-2xl p-1.5 z-20 shadow-2xl glass-card border border-border-subtle"
              >
                <div className="px-3 py-2 border-b border-border-subtle mb-1">
                  <div className="text-xs font-bold text-ink-900">{displayName}</div>
                  <div className="text-[10px] text-ink-500 font-medium truncate">{user?.email || 'Workspace Member'}</div>
                </div>
                <button
                  onClick={() => { setUserMenuOpen(false); navigate('/settings'); }}
                  className="w-full flex items-center gap-2.5 px-3 py-2 text-xs text-ink-700 hover:bg-surface-2 transition-colors rounded-xl font-medium"
                >
                  <Settings className="w-3.5 h-3.5" />
                  Account Settings
                </button>
                <button
                  onClick={handleLogout}
                  className="w-full flex items-center gap-2.5 px-3 py-2 text-xs text-red-600 hover:bg-red-50 dark:hover:bg-red-950/30 transition-colors rounded-xl font-medium"
                >
                  <LogOut className="w-3.5 h-3.5" />
                  Sign out
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </aside>
  )
}

/* ─── Layout ────────────────────────────────────────────────── */
const Layout = () => {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false)
  const navigate = useNavigate()
  const location = useLocation()
  const pageTitle = getPageTitle(location.pathname)

  useEffect(() => {
    let cancelled = false
    api.get('/api/onboarding/state').then((response) => {
      if (cancelled || !response.data?.show_welcome) return
      if (location.pathname === '/dashboard') navigate('/getting-started', { replace: true })
    }).catch(() => {})
    return () => { cancelled = true }
  }, [location.pathname, navigate])

  // Global Cmd+K / Ctrl+K listener
  useEffect(() => {
    const handleKeyDown = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setCommandPaletteOpen((prev) => !prev)
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [])

  return (
    <div className="workspace-shell flex h-screen overflow-hidden">
      {/* Global ⌘K Command Palette */}
      <CommandPalette
        isOpen={commandPaletteOpen}
        onClose={() => setCommandPaletteOpen(false)}
      />

      {/* Accessibility: skip to main content */}
      <a href="#main-content" className="skip-link">
        Skip to content
      </a>

      {/* Desktop sidebar — always visible */}
      <div className="hidden md:flex shrink-0">
        <Sidebar />
      </div>

      {/* Mobile sidebar overlay */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-40 md:hidden"
          onClick={() => setSidebarOpen(false)}
        >
          <div className="absolute inset-0 bg-black/70 backdrop-blur-sm modal-backdrop" />
        </div>
      )}
      <div
        className={`fixed inset-y-0 left-0 z-50 md:hidden w-64 transition-transform duration-300 ease-out ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <Sidebar onClose={() => setSidebarOpen(false)} />
      </div>

      {/* Main area */}
      <div className="workspace-main flex flex-col flex-1 min-w-0 overflow-hidden">

        {/* Global Desktop & Mobile Topbar */}
        <header
          className="h-[64px] px-6 shrink-0 bg-surface-0 flex items-center justify-between z-10"
          style={{
            borderBottom: '1px solid var(--border-subtle)',
          }}
        >
          {/* Left: Mobile hamburger or Desktop breadcrumbs */}
          <div className="flex items-center gap-3">
            <button
              onClick={() => setSidebarOpen(true)}
              className="md:hidden text-ink-600 hover:text-ink-900 transition-colors p-1"
              aria-label="Open navigation menu"
            >
              <Menu className="w-5 h-5" strokeWidth={1.75} />
            </button>

            <div className="flex items-center gap-2 text-sm">
              <span className="font-semibold text-ink-400 hidden sm:inline">Prosario</span>
              <ChevronRight className="w-3.5 h-3.5 text-ink-300 hidden sm:inline" />
              <span className="font-display font-bold text-ink-900 text-base">
                {pageTitle}
              </span>
            </div>
          </div>

          {/* Right: Quick Action Launchpad */}
          <div className="flex items-center gap-3">
            {/* Quick search shortcut button (desktop + mobile) */}
            <button
              type="button"
              onClick={() => setCommandPaletteOpen(true)}
              aria-label="Open command palette"
              className="flex items-center gap-2 px-2.5 lg:px-3 py-1.5 rounded-xl bg-surface-1 border border-border-subtle text-xs text-ink-500 hover:border-brand-500 hover:text-brand-600 transition-all group"
            >
              <Search className="w-3.5 h-3.5 text-ink-400 group-hover:text-brand-600 transition-colors" />
              <span className="hidden lg:inline">Search leads, pages, actions...</span>
              <kbd className="hidden lg:inline px-1.5 py-0.5 rounded bg-surface-3 text-[10px] font-mono font-bold text-ink-500">
                ⌘K
              </kbd>
            </button>

            <FeedbackWidget />
            {/* + New Campaign Button */}
            <button
              onClick={() => navigate('/campaigns')}
              className="workspace-campaign-action btn-primary-glow bg-brand-500 hover:bg-brand-600 active:scale-[0.98] text-white px-3.5 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 transition-all shadow-sm"
            >
              <Plus className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">New Campaign</span>
            </button>
          </div>
        </header>

        {/* Page content */}
        <main
          id="main-content"
          className="flex-1 overflow-y-auto bg-surface-1"
          tabIndex={-1}
        >
          <div className="page-enter">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  )
}

export default Layout
