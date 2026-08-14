import { Outlet, Link, useNavigate, useLocation } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useTheme } from '../context/ThemeContext'
import { useState } from 'react'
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
} from 'lucide-react'

/* ─── Navigation items ─────────────────────────────────────── */
const mainNav = [
  { name: 'Dashboard',      to: '/dashboard',      icon: LayoutDashboard },
  { name: 'Leads',          to: '/leads',           icon: Users },
  { name: 'Discover',       to: '/discover-leads',  icon: Search },
  { name: 'Campaigns',      to: '/campaigns',       icon: Mail },
  { name: 'Deliverability', to: '/deliverability',  icon: ShieldCheck },
  { name: 'Mailboxes',      to: '/mailboxes',       icon: Inbox },
  { name: 'Analytics',      to: '/metrics',         icon: BarChart2 },
]

const bottomNav = [
  { name: 'Settings', to: '/settings', icon: Settings },
]

const allNav = [...mainNav, ...bottomNav]

function getPageTitle(pathname) {
  const match = allNav.find(
    (item) => pathname === item.to || pathname.startsWith(item.to + '/')
  )
  return match?.name ?? 'Prosario'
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
          fontSize: Math.round(size * 0.5),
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
      className={`group relative flex items-center gap-3 px-3 py-2 rounded-lg text-[13px] font-medium transition-all duration-150 select-none ${
        isActive
          ? 'text-brand-700'
          : 'text-ink-500 hover:text-ink-800'
      }`}
      style={
        isActive
          ? { background: 'rgba(99,91,255,0.08)', boxShadow: 'inset 0 0 0 1px rgba(99,91,255,0.15)' }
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
          className="absolute left-0 top-[20%] bottom-[20%] w-[2.5px] rounded-r-full"
          style={{
            background: 'linear-gradient(180deg, #7c6fff, #635bff)',
            boxShadow: '0 0 8px rgba(99, 91, 255, 0.5)',
          }}
        />
      )}

      {/* Icon */}
      <span
        className={`w-5 h-5 shrink-0 flex items-center justify-center transition-colors duration-150 ${
          isActive ? 'text-brand-600' : 'text-ink-400 group-hover:text-ink-600'
        }`}
      >
        <Icon className="w-[15px] h-[15px]" strokeWidth={isActive ? 2 : 1.75} />
      </span>

      <span className="truncate flex-1">{item.name}</span>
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
  const displayName = user?.full_name || user?.email || ''
  const email = user?.email || ''

  return (
    <aside
      className="flex flex-col w-60 h-full sidebar-scroll overflow-y-auto"
      style={{
        background: 'var(--surface-0)',
        borderRight: '1px solid var(--border-subtle)',
      }}
    >
      {/* Wordmark & Theme Toggle */}
      <div
        className="flex items-center px-4 h-[58px] shrink-0"
        style={{ borderBottom: '1px solid var(--border-subtle)' }}
      >
        <div className="flex items-center gap-2.5">
          <ProsarioMark size={30} />
          <span
            className="font-bold text-[15px] tracking-[-0.02em] text-ink-900"
            style={{ fontFamily: 'Syne, system-ui, sans-serif' }}
          >
            Prosario
          </span>
        </div>
        
        <div className="ml-auto flex items-center gap-2">
          <button
            onClick={toggleTheme}
            title={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
            className="w-8 h-8 flex items-center justify-center rounded-full text-ink-500 hover:text-ink-900 hover:bg-surface-2 transition-colors"
          >
            {isDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </button>
          
          {onClose && (
            <button
              onClick={onClose}
              className="w-8 h-8 flex items-center justify-center rounded-full text-ink-500 hover:text-ink-900 hover:bg-surface-2 transition-colors"
              aria-label="Close navigation"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {/* Main nav */}
      <nav className="flex-1 px-2 pt-3 pb-2" aria-label="Main navigation">
        <p className="px-3 mb-1.5 text-[10px] font-bold uppercase tracking-[0.14em] text-ink-400">
          Platform
        </p>
        <div className="space-y-0.5">
          {mainNav.map((item) => (
            <NavItem key={item.to} item={item} isActive={isActive(item.to)} onClick={onClose} />
          ))}
        </div>

        <div style={{ borderTop: '1px solid var(--border-subtle)', margin: '12px 0 10px' }} />

        <p className="px-3 mb-1.5 text-[10px] font-bold uppercase tracking-[0.14em] text-ink-400">
          Account
        </p>
        <div className="space-y-0.5">
          {bottomNav.map((item) => (
            <NavItem key={item.to} item={item} isActive={isActive(item.to)} onClick={onClose} />
          ))}
        </div>
      </nav>

      {/* User footer */}
      <div
        className="px-2 pb-3 shrink-0 pt-2"
        style={{ borderTop: '1px solid var(--border-subtle)' }}
      >
        <div className="relative">
          <button
            onClick={() => setUserMenuOpen((v) => !v)}
            className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg transition-colors duration-150"
            onMouseEnter={e => (e.currentTarget.style.background = 'var(--surface-2)')}
            onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
            aria-expanded={userMenuOpen}
            aria-label="User menu"
          >
            {/* Avatar */}
            <div
              className="w-7 h-7 rounded-full flex items-center justify-center text-white text-[11px] font-bold shrink-0"
              style={{
                background: 'linear-gradient(135deg, #2563eb, #3b82f6)',
                boxShadow: '0 0 0 2px rgba(59, 130, 246, 0.2)',
              }}
            >
              {initial}
            </div>
            <div className="flex-1 text-left min-w-0">
              <p className="text-[11px] font-semibold text-ink-900 truncate leading-tight">{displayName}</p>
              {displayName !== email && (
                <p className="text-[10px] text-ink-500 truncate leading-tight">{email}</p>
              )}
            </div>
            <ChevronDown
              className={`w-3.5 h-3.5 shrink-0 transition-transform duration-150 text-ink-400 ${userMenuOpen ? 'rotate-180' : ''}`}
            />
          </button>

          {userMenuOpen && (
            <>
              <div className="fixed inset-0 z-10" onClick={() => setUserMenuOpen(false)} />
              <div
                className="absolute bottom-full left-0 right-0 mb-1.5 rounded-xl py-1.5 z-20 animate-scale-in"
                style={{
                  background: 'var(--surface-0)',
                  border: '1px solid var(--border-subtle)',
                  boxShadow: '0 8px 32px rgba(0,0,0,0.08)',
                }}
              >
                <button
                  onClick={handleLogout}
                  className="w-full flex items-center gap-2.5 px-3 py-2 text-[13px] text-red-600 hover:bg-red-50 transition-colors rounded-lg mx-1 w-[calc(100%-8px)]"
                >
                  <LogOut className="w-3.5 h-3.5 shrink-0" strokeWidth={1.75} />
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
  const location = useLocation()
  const pageTitle = getPageTitle(location.pathname)

  return (
    <div className="flex h-screen overflow-hidden bg-surface-1">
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
        className={`fixed inset-y-0 left-0 z-50 md:hidden w-60 transition-transform duration-250 ease-out ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <Sidebar onClose={() => setSidebarOpen(false)} />
      </div>

      {/* Main area */}
      <div className="flex flex-col flex-1 min-w-0 overflow-hidden">
        {/* Mobile topbar */}
        <header
          className="md:hidden flex items-center gap-3 h-14 px-4 shrink-0 bg-surface-0"
          style={{
            borderBottom: '1px solid var(--border-subtle)',
          }}
        >
          <button
            onClick={() => setSidebarOpen(true)}
            className="text-ink-600 hover:text-ink-900 transition-colors"
            aria-label="Open navigation menu"
          >
            <Menu className="w-5 h-5" strokeWidth={1.75} />
          </button>
          <div className="flex items-center gap-2">
            <ProsarioMark size={24} />
            <span
              className="text-ink-900 font-bold text-sm"
              style={{ fontFamily: 'Syne, system-ui, sans-serif' }}
            >
              {pageTitle}
            </span>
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
