import { Outlet, Link, useNavigate, useLocation } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useTheme } from '../context/ThemeContext'
import { useState, useEffect } from 'react'
import CommandPalette from './CommandPalette'
import {
  Users,
  Search,
  Mail,
  BarChart2,
  ShieldCheck,
  Settings,
  LogOut,
  Menu,
  X,
  LayoutDashboard,
  Inbox,
  ChevronDown,
  Sun,
  Moon,
  Plus,
  Command,
  Bell,
  Sparkles,
  MessageSquare,
  ExternalLink,
  ChevronRight
} from 'lucide-react'

/* ─── Navigation items ─────────────────────────────────────── */
const mainNav = [
  { name: 'Dashboard',      to: '/dashboard',      icon: LayoutDashboard },
  { name: 'Getting Started', to: '/getting-started', icon: Sparkles },
  { name: 'Leads',          to: '/leads',           icon: Users,          badge: 'Live' },
  { name: 'Discover',       to: '/discover-leads',  icon: Search,         badge: 'AI' },
  { name: 'Campaigns',      to: '/campaigns',       icon: Mail },
  { name: 'Deliverability', to: '/deliverability',  icon: ShieldCheck,    badge: '99%' },
  { name: 'Mailboxes',      to: '/mailboxes',       icon: Inbox },
  { name: 'Analytics',      to: '/metrics',         icon: BarChart2 },
]

const bottomNav = [
  { name: 'Pricing & Plans', to: '/pricing', icon: Sparkles },
  { name: 'Settings', to: '/settings', icon: Settings },
]

const allNav = [...mainNav, ...bottomNav]

function getPageTitle(pathname) {
  const match = allNav.find(
    (item) => pathname === item.to || pathname.startsWith(item.to + '/')
  )
  return match?.name ?? 'Dashboard'
}

/* ─── Prosario Logo Mark ────────────────────────────────────── */
function ProsarioMark({ size = 32 }) {
  return (
    <div
      style={{
        width: size,
        height: size,
        borderRadius: Math.round(size * 0.28),
        background: 'linear-gradient(145deg, #7c6fff 0%, #635bff 60%, #5449eb 100%)',
        boxShadow: '0 0 0 1px rgba(99,91,255,0.25), 0 2px 8px rgba(99,91,255,0.35)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        flexShrink: 0,
      }}
    >
      <span
        style={{
          fontFamily: 'Outfit, system-ui, sans-serif',
          fontWeight: 800,
          fontSize: Math.round(size * 0.52),
          color: '#ffffff',
          letterSpacing: '-0.04em',
          lineHeight: 1,
          userSelect: 'none',
        }}
      >
        P
      </span>
    </div>
  )
}

/* ─── Nav Item ──────────────────────────────────────────────── */
function NavItem({ item, isActive, onClick }) {
  const Icon = item.icon
  return (
    <Link
      to={item.to}
      onClick={onClick}
      className={`group relative flex items-center gap-3 px-3 py-2 rounded-xl text-[13px] font-medium transition-all duration-150 select-none ${
        isActive
          ? 'text-brand-600 font-semibold'
          : 'text-ink-500 hover:text-ink-900'
      }`}
      style={
        isActive
          ? { background: 'rgba(99,91,255,0.08)', boxShadow: 'inset 0 0 0 1px rgba(99,91,255,0.18)' }
          : {}
      }
      onMouseEnter={e => {
        if (!isActive) e.currentTarget.style.background = 'var(--surface-2)'
      }}
      onMouseLeave={e => {
        if (!isActive) e.currentTarget.style.background = 'transparent'
      }}
    >
      {/* Active brand left rail */}
      {isActive && (
        <span
          className="absolute left-0 top-[20%] bottom-[20%] w-[3px] rounded-r-full"
          style={{
            background: 'linear-gradient(180deg, #7c6fff, #635bff)',
            boxShadow: '0 0 10px rgba(99, 91, 255, 0.6)',
          }}
        />
      )}

      {/* Icon */}
      <span
        className={`w-5 h-5 shrink-0 flex items-center justify-center transition-colors duration-150 ${
          isActive ? 'text-brand-600' : 'text-ink-400 group-hover:text-ink-600'
        }`}
      >
        <Icon className="w-[16px] h-[16px]" strokeWidth={isActive ? 2.2 : 1.75} />
      </span>

      <span className="truncate flex-1">{item.name}</span>

      {/* Badge Pill */}
      {item.badge && (
        <span className={`px-1.5 py-0.5 rounded-md text-[10px] font-mono font-bold tracking-tight ${
          isActive 
            ? 'bg-brand-500 text-white' 
            : 'bg-surface-2 text-ink-500 group-hover:bg-surface-3 group-hover:text-ink-700'
        }`}>
          {item.badge}
        </span>
      )}
    </Link>
  )
}

/* ─── Sidebar ───────────────────────────────────────────────── */
function Sidebar({ onClose }) {
  const { logout, user } = useAuth()
  const { isDark, toggleTheme } = useTheme()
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
      className="flex flex-col w-64 h-full sidebar-scroll overflow-y-auto"
      style={{
        background: 'var(--surface-0)',
        borderRight: '1px solid var(--border-subtle)',
      }}
    >
      {/* Wordmark & Theme Toggle */}
      <div
        className="flex items-center justify-between px-4 h-[64px] shrink-0"
        style={{ borderBottom: '1px solid var(--border-subtle)' }}
      >
        <Link to="/dashboard" className="flex items-center gap-2.5 group">
          <ProsarioMark size={30} />
          <div className="flex flex-col">
            <span
              className="font-bold text-[16px] tracking-tight text-ink-900 leading-tight"
              style={{ fontFamily: 'Outfit, system-ui, sans-serif' }}
            >
              Prosario
            </span>
            <span className="text-[10px] text-brand-600 font-semibold uppercase tracking-wider">
              Outbound OS
            </span>
          </div>
        </Link>
        
        <div className="flex items-center gap-1">
          <button
            onClick={toggleTheme}
            title={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
            className="w-8 h-8 flex items-center justify-center rounded-xl text-ink-500 hover:text-ink-900 hover:bg-surface-2 transition-all"
          >
            {isDark ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4" />}
          </button>
          
          {onClose && (
            <button
              onClick={onClose}
              className="w-8 h-8 flex items-center justify-center rounded-xl text-ink-500 hover:text-ink-900 hover:bg-surface-2 transition-colors"
              aria-label="Close navigation"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {/* Main nav */}
      <nav className="flex-1 px-3 pt-4 pb-2" aria-label="Main navigation">
        <p className="px-3 mb-2 text-[10px] font-bold uppercase tracking-[0.14em] text-ink-400">
          Platform
        </p>
        <div className="space-y-1">
          {mainNav.map((item) => (
            <NavItem key={item.to} item={item} isActive={isActive(item.to)} onClick={onClose} />
          ))}
        </div>

        <div style={{ borderTop: '1px solid var(--border-subtle)', margin: '14px 0 12px' }} />

        <p className="px-3 mb-2 text-[10px] font-bold uppercase tracking-[0.14em] text-ink-400">
          Management
        </p>
        <div className="space-y-1">
          {bottomNav.map((item) => (
            <NavItem key={item.to} item={item} isActive={isActive(item.to)} onClick={onClose} />
          ))}
        </div>
      </nav>

      {/* Feedback and deliverability help */}
      <div className="px-3 py-2">
        <Link
          to="/deliverability"
          className="block p-3 rounded-2xl bg-surface-1 border border-border-subtle text-xs hover:border-brand-500/30 transition-colors"
        >
          <span className="font-semibold text-ink-700 flex items-center gap-1.5">
            <ShieldCheck className="w-3.5 h-3.5 text-brand-600" />
            Sending health & risks
          </span>
          <span className="block text-[10px] text-ink-400 mt-1">Review measured account signals</span>
        </Link>
        <a
          href={`mailto:${import.meta.env.VITE_FEEDBACK_EMAIL || ''}?subject=Feedback%20for%20Prosario&body=What%20were%20you%20trying%20to%20do%3F%0A%0AWhat%20happened%3F`}
          className="mt-2 w-full flex items-center gap-2 px-3 py-2 rounded-xl text-xs font-semibold text-ink-600 hover:text-brand-600 hover:bg-surface-2 transition-colors"
          aria-label="Send feedback about Prosario"
          title="Send feedback"
        >
          <MessageSquare className="w-3.5 h-3.5" />
          Send feedback
        </a>
      </div>

      {/* User footer */}
      <div
        className="px-3 pb-4 shrink-0 pt-2"
        style={{ borderTop: '1px solid var(--border-subtle)' }}
      >
        <div className="relative">
          <button
            onClick={() => setUserMenuOpen((v) => !v)}
            className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-xl transition-all duration-150 bg-surface-1/60 hover:bg-surface-2 border border-border-subtle"
            aria-expanded={userMenuOpen}
            aria-label="User menu"
          >
            {/* Avatar */}
            <div
              className="w-8 h-8 rounded-xl flex items-center justify-center text-white text-xs font-bold shrink-0 shadow-sm"
              style={{
                background: 'linear-gradient(135deg, #635bff, #4f46e5)',
              }}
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
                  <div className="text-[10px] text-brand-600 font-semibold">Pro Growth Tier</div>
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
    <div className="flex h-screen overflow-hidden bg-surface-1">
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
        className={`fixed inset-y-0 left-0 z-50 md:hidden w-64 transition-transform duration-250 ease-out ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <Sidebar onClose={() => setSidebarOpen(false)} />
      </div>

      {/* Main area */}
      <div className="flex flex-col flex-1 min-w-0 overflow-hidden">
        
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
            {/* Quick search shortcut pill */}
            <div 
              onClick={() => setCommandPaletteOpen(true)}
              className="hidden lg:flex items-center gap-2 px-3 py-1.5 rounded-xl bg-surface-1 border border-border-subtle text-xs text-ink-500 cursor-pointer hover:border-brand-500 hover:text-brand-600 transition-all select-none group"
            >
              <Search className="w-3.5 h-3.5 text-ink-400 group-hover:text-brand-600 transition-colors" />
              <span>Search leads, pages, actions...</span>
              <kbd className="px-1.5 py-0.5 rounded bg-surface-3 text-[10px] font-mono font-bold text-ink-500">
                ⌘K
              </kbd>
            </div>

            {/* + New Campaign Button */}
            <button
              onClick={() => navigate('/campaigns')}
              className="btn-primary-glow bg-brand-500 hover:bg-brand-600 active:scale-[0.98] text-white px-3.5 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 transition-all shadow-sm"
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

