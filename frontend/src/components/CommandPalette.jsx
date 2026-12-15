import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTheme } from '../context/ThemeContext'
import {
  Search,
  LayoutDashboard,
  Users,
  Mail,
  ShieldCheck,
  Inbox,
  BarChart2,
  Settings,
  Sparkles,
  Plus,
  Sun,
  Moon,
  ArrowRight,
  X,
  Zap,
  Building2,
  Gauge,
} from 'lucide-react'
import api from '../api'

export default function CommandPalette({ isOpen, onClose }) {
  const [query, setQuery] = useState('')
  const [selectedIndex, setSelectedIndex] = useState(0)
  const [leadResults, setLeadResults] = useState([])
  const [searchingLeads, setSearchingLeads] = useState(false)
  const inputRef = useRef(null)
  const navigate = useNavigate()
  const { theme, toggleTheme } = useTheme()

  // Reset state and focus input when modal opens
  useEffect(() => {
    if (isOpen) {
      setQuery('')
      setSelectedIndex(0)
      setLeadResults([])
      setTimeout(() => inputRef.current?.focus(), 50)
    }
  }, [isOpen])

  // Global Esc key listener
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === 'Escape' && isOpen) {
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [isOpen, onClose])

  // Debounced search for leads when query length >= 2
  useEffect(() => {
    if (!query.trim() || query.length < 2) {
      setLeadResults([])
      return
    }

    const timer = setTimeout(async () => {
      try {
        setSearchingLeads(true)
        const res = await api.get('/leads', { params: { search: query, page: 1, page_size: 5 } })
        if (Array.isArray(res.data)) {
          setLeadResults(res.data.slice(0, 4))
        } else if (Array.isArray(res.data?.leads)) {
          setLeadResults(res.data.leads.slice(0, 4))
        } else if (Array.isArray(res.data?.items)) {
          setLeadResults(res.data.items.slice(0, 4))
        }
      } catch {
        // silently fallback
      } finally {
        setSearchingLeads(false)
      }
    }, 250)

    return () => clearTimeout(timer)
  }, [query])

  const navigationItems = [
    { name: 'Dashboard', to: '/dashboard', icon: LayoutDashboard, category: 'Navigation' },
    { name: 'AI Lead Discovery', to: '/discover-leads', icon: Search, category: 'Navigation' },
    { name: 'Contact Database (Leads)', to: '/leads', icon: Users, category: 'Navigation' },
    { name: 'Campaigns & Sequences', to: '/campaigns', icon: Mail, category: 'Navigation' },
    { name: 'Deliverability Sentinel', to: '/deliverability', icon: ShieldCheck, category: 'Navigation' },
    { name: 'Mailboxes & Warmup', to: '/mailboxes', icon: Inbox, category: 'Navigation' },
    { name: 'Conversion Analytics', to: '/metrics', icon: BarChart2, category: 'Navigation' },
    { name: 'Webhooks Debug', to: '/webhooks', icon: Zap, category: 'Navigation' },
    { name: 'Workspace Settings', to: '/settings', icon: Settings, category: 'Navigation' },
    { name: 'Usage & Quotas', to: '/usage', icon: Gauge, category: 'Navigation' },
    { name: 'Pricing & Plans', to: '/pricing', icon: Sparkles, category: 'Navigation' },
  ]

  const actionItems = [
    {
      name: 'Create New Campaign',
      icon: Plus,
      category: 'Actions',
      perform: () => { navigate('/campaigns'); onClose() }
    },
    {
      name: 'Discover New Companies',
      icon: Zap,
      category: 'Actions',
      perform: () => { navigate('/discover-leads'); onClose() }
    },
    {
      name: `Toggle Theme (Currently ${theme === 'dark' ? 'Dark' : 'Light'})`,
      icon: theme === 'dark' ? Sun : Moon,
      category: 'Actions',
      perform: () => { toggleTheme(); onClose() }
    },
  ]

  // Filter items by query
  const q = query.toLowerCase().trim()
  const filteredNav = navigationItems.filter(item => item.name.toLowerCase().includes(q))
  const filteredActions = actionItems.filter(item => item.name.toLowerCase().includes(q))

  // Lead items formatted as selectable options
  const formattedLeads = leadResults.map(lead => ({
    name: `${lead.first_name || ''} ${lead.last_name || ''}`.trim() || lead.email,
    sub: lead.company || lead.company_name || lead.email,
    icon: Building2,
    category: 'Matching Contacts',
    perform: () => {
      navigate('/leads')
      onClose()
    }
  }))

  const allFilteredItems = [
    ...formattedLeads,
    ...filteredActions.map(a => ({ ...a, onSelect: a.perform })),
    ...filteredNav.map(n => ({ ...n, onSelect: () => { navigate(n.to); onClose() } })),
  ]

  // Keyboard navigation inside command palette
  const handleInputKeyDown = (e) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setSelectedIndex(prev => (prev + 1) % (allFilteredItems.length || 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setSelectedIndex(prev => (prev - 1 + allFilteredItems.length) % (allFilteredItems.length || 1))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      if (allFilteredItems[selectedIndex]) {
        allFilteredItems[selectedIndex].onSelect()
      }
    }
  }

  if (!isOpen) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-20 sm:pt-28 px-4"
      role="dialog"
      aria-modal="true"
      aria-label="Command palette"
    >
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/60 backdrop-blur-md transition-opacity duration-200"
        onClick={onClose}
      />

      {/* Modal Card */}
      <div className="relative w-full max-w-xl glass-card rounded-3xl overflow-hidden shadow-2xl z-10 border border-border-subtle bg-surface-0">
        
        {/* Search Input Bar */}
        <div className="flex items-center px-4 py-3.5 border-b border-border-subtle gap-3">
          <Search className="w-5 h-5 text-brand-600 shrink-0" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => { setQuery(e.target.value); setSelectedIndex(0) }}
            onKeyDown={handleInputKeyDown}
            placeholder="Type a command, page name, or lead..."
            className="flex-1 bg-transparent text-sm text-ink-900 placeholder-ink-400 focus:outline-none font-medium"
          />
          {query ? (
            <button
              onClick={() => { setQuery(''); inputRef.current?.focus() }}
              className="text-ink-400 hover:text-ink-700 p-1"
            >
              <X className="w-4 h-4" />
            </button>
          ) : (
            <span className="px-2 py-0.5 rounded bg-surface-2 text-[11px] font-mono font-bold text-ink-400">
              ESC
            </span>
          )}
        </div>

        {/* Results List */}
        <div className="max-h-[380px] overflow-y-auto p-2 space-y-1">
          {allFilteredItems.length === 0 ? (
            <div className="py-10 text-center text-xs text-ink-400">
              {searchingLeads ? 'Searching live contact database...' : `No matching commands or contacts for "${query}"`}
            </div>
          ) : (
            allFilteredItems.map((item, idx) => {
              const Icon = item.icon
              const isSelected = idx === selectedIndex
              return (
                <div
                  key={idx}
                  onClick={() => item.onSelect()}
                  onMouseEnter={() => setSelectedIndex(idx)}
                  className={`flex items-center justify-between px-3.5 py-2.5 rounded-2xl cursor-pointer transition-all duration-100 ${
                    isSelected
                      ? 'bg-brand-500 text-white shadow-sm'
                      : 'hover:bg-surface-2 text-ink-800'
                  }`}
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <div
                      className={`w-8 h-8 rounded-xl flex items-center justify-center shrink-0 ${
                        isSelected
                          ? 'bg-white/20 text-white'
                          : 'bg-surface-2 text-brand-600'
                      }`}
                    >
                      <Icon className="w-4 h-4" />
                    </div>
                    <div className="min-w-0">
                      <p className={`text-xs font-bold truncate leading-tight ${isSelected ? 'text-white' : 'text-ink-900'}`}>
                        {item.name}
                      </p>
                      <p className={`text-[10px] truncate ${isSelected ? 'text-white/80' : 'text-ink-400'}`}>
                        {item.sub || item.category}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0 pl-2">
                    {isSelected && (
                      <span className="text-[10px] font-mono bg-white/20 text-white px-1.5 py-0.5 rounded font-bold">
                        ↵ select
                      </span>
                    )}
                    <ArrowRight className={`w-3.5 h-3.5 ${isSelected ? 'text-white' : 'text-ink-300'}`} />
                  </div>
                </div>
              )
            })
          )}
        </div>

        {/* Footer info bar */}
        <div className="px-4 py-2.5 bg-surface-1 border-t border-border-subtle flex items-center justify-between text-[11px] text-ink-400">
          <div className="flex items-center gap-3">
            <span>↑↓ to navigate</span>
            <span>↵ to select</span>
            <span>esc to dismiss</span>
          </div>
          <span className="text-[10px] font-medium text-brand-600">Prosario Spotlight</span>
        </div>

      </div>
    </div>
  )
}
