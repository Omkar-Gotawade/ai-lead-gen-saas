/**
 * AiDiscovery — AI-powered lead discovery page.
 *
 * Phase 1: User describes their business + selects lead count → "Discover Leads"
 * Phase 2: Animated AI analysis (ICP + strategies + live job progress)
 * Phase 3: Enriched lead cards (score ring + buying signals + actions)
 */
import { useState, useEffect, useRef } from "react"
import {
  Sparkles, Zap, Brain, Clock, CheckCircle, AlertCircle,
  Loader2, ArrowRight, History, ChevronRight, Trash2,
  RefreshCw, Users, Star,
} from "lucide-react"
import api from "../api/axios"
import { Card, CardHeader, CardTitle, CardContent } from "../components/ui/Card"
import Badge from "../components/ui/Badge"
import Button from "../components/ui/Button"
import { Alert, AlertDescription } from "../components/ui/Alert"
import IcpCard from "../components/ai-discovery/IcpCard"
import StrategyChips from "../components/ai-discovery/StrategyChips"
import AiLeadCard from "../components/ai-discovery/AiLeadCard"

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------
const LEAD_COUNT_OPTIONS = [10, 25, 50, 100]
const POLL_INTERVAL_MS = 4000

const PHASE_ANALYZING  = "analyzing"
const PHASE_DISCOVERING = "discovering"
const PHASE_QUALIFYING = "qualifying"
const PHASE_COMPLETED  = "completed"
const PHASE_FAILED     = "failed"

const EXAMPLE_DESCRIPTIONS = [
  "I run a B2B SaaS company that helps e-commerce brands reduce cart abandonment with AI-powered exit-intent popups. My ideal customers are DTC brands doing $1M+ in revenue with a Shopify store.",
  "We offer fractional CFO services to early-stage startups (Series A/B). We help founders with financial modeling, investor reporting, and burn rate management.",
  "My agency builds custom Salesforce integrations for mid-market financial services companies. We work with RevOps and Sales Ops leaders who are scaling their CRM stack.",
]

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
function overallProgress(childJobs) {
  if (!childJobs?.length) return 0
  const done = childJobs.filter((j) => ["completed", "failed"].includes(j.status)).length
  return Math.round((done / childJobs.length) * 100)
}

function statusVariant(s) {
  if (s === PHASE_COMPLETED) return "success"
  if (s === PHASE_FAILED)    return "destructive"
  if ([PHASE_ANALYZING, PHASE_DISCOVERING, PHASE_QUALIFYING].includes(s)) return "default"
  return "secondary"
}

function statusLabel(s) {
  const labels = {
    analyzing:   "AI Analyzing",
    discovering: "Searching",
    qualifying:  "Qualifying",
    completed:   "Complete",
    failed:      "Failed",
  }
  return labels[s] || s
}

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

function AnimatedDots() {
  return (
    <span className="inline-flex gap-1 ml-1">
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="w-1 h-1 rounded-full bg-amber-400 animate-bounce"
          style={{ animationDelay: `${i * 0.15}s` }}
        />
      ))}
    </span>
  )
}

function PhaseBar({ status }) {
  const phases = [
    { key: PHASE_ANALYZING,   label: "AI Analysis" },
    { key: PHASE_DISCOVERING, label: "Lead Search" },
    { key: PHASE_QUALIFYING,  label: "Qualification" },
    { key: PHASE_COMPLETED,   label: "Complete" },
  ]
  const currentIdx = phases.findIndex((p) => p.key === status)

  return (
    <div className="flex items-center gap-2">
      {phases.map((phase, i) => {
        const done    = i < currentIdx || status === PHASE_COMPLETED
        const active  = i === currentIdx && status !== PHASE_COMPLETED
        const pending = i > currentIdx

        return (
          <div key={phase.key} className="flex items-center gap-2 flex-1 min-w-0">
            <div className="flex flex-col items-center min-w-0">
              <div
                className="w-6 h-6 rounded-full flex items-center justify-center text-[10px] font-bold transition-all duration-300"
                style={{
                  background: done
                    ? "#22c55e"
                    : active
                    ? "rgba(245,158,11,0.2)"
                    : "rgba(255,255,255,0.05)",
                  border: done
                    ? "none"
                    : active
                    ? "1px solid #f59e0b"
                    : "1px solid rgba(255,255,255,0.1)",
                  color: done ? "white" : active ? "#f59e0b" : "rgba(255,255,255,0.2)",
                }}
              >
                {done ? <CheckCircle className="w-3.5 h-3.5" /> : i + 1}
              </div>
              <span
                className="text-[9px] mt-1 font-medium"
                style={{
                  color: done ? "#22c55e" : active ? "#f59e0b" : "rgba(255,255,255,0.2)",
                }}
              >
                {phase.label}
              </span>
            </div>
            {i < phases.length - 1 && (
              <div
                className="flex-1 h-px mt-[-16px] transition-all duration-500"
                style={{
                  background: done ? "#22c55e" : "rgba(255,255,255,0.06)",
                }}
              />
            )}
          </div>
        )
      })}
    </div>
  )
}

function SessionHistoryItem({ session, onClick, onDelete }) {
  const truncated =
    session.business_description.length > 70
      ? session.business_description.slice(0, 70) + "…"
      : session.business_description

  return (
    <div className="group flex items-start gap-2 p-3 rounded-lg transition-colors hover:bg-white/[0.03] cursor-pointer" onClick={onClick}>
      <div className="flex-1 min-w-0">
        <p className="text-[12px] text-white/70 leading-snug">{truncated}</p>
        <div className="flex items-center gap-2 mt-1.5">
          <Badge variant={statusVariant(session.status)} size="xs" className="capitalize">
            {statusLabel(session.status)}
          </Badge>
          {session.leads_found > 0 && (
            <span className="text-[11px] text-emerald-400 font-medium">{session.leads_found} leads</span>
          )}
          <span className="text-[10px] text-white/20">
            {new Date(session.created_at).toLocaleDateString()}
          </span>
        </div>
      </div>
      <button
        onClick={(e) => { e.stopPropagation(); onDelete(session.id) }}
        className="opacity-0 group-hover:opacity-100 p-1 rounded text-white/20 hover:text-red-400 transition-all"
      >
        <Trash2 className="w-3 h-3" />
      </button>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Main Page
// ---------------------------------------------------------------------------
export default function AiDiscovery() {
  const [description, setDescription]     = useState("")
  const [maxLeads, setMaxLeads]           = useState(25)
  const [loading, setLoading]             = useState(false)
  const [session, setSession]             = useState(null)
  const [results, setResults]             = useState(null)
  const [error, setError]                 = useState(null)
  const [sessions, setSessions]           = useState([])
  const [exampleIdx, setExampleIdx]       = useState(0)
  const pollRef                           = useRef(null)
  const textareaRef                       = useRef(null)

  // Fetch session history on mount
  useEffect(() => {
    fetchSessions()
  }, [])

  // Poll when session is active
  useEffect(() => {
    if (!session) return
    if ([PHASE_COMPLETED, PHASE_FAILED].includes(session.status)) {
      clearInterval(pollRef.current)
      if (session.status === PHASE_COMPLETED) fetchResults(session.id)
      return
    }
    pollRef.current = setInterval(() => pollStatus(session.id), POLL_INTERVAL_MS)
    return () => clearInterval(pollRef.current)
  }, [session?.id, session?.status])

  const fetchSessions = async () => {
    try {
      const res = await api.get("/api/ai-discovery/sessions", { params: { limit: 15 } })
      setSessions(res.data)
    } catch (_) {}
  }

  const pollStatus = async (sessionId) => {
    try {
      const res = await api.get(`/api/ai-discovery/${sessionId}/status`)
      setSession(res.data)
    } catch (err) {
      console.error("Poll error:", err)
    }
  }

  const fetchResults = async (sessionId) => {
    try {
      const res = await api.get(`/api/ai-discovery/${sessionId}/results`)
      setResults(res.data)
    } catch (err) {
      console.error("Results error:", err)
    }
  }

  const handleStart = async (e) => {
    e.preventDefault()
    if (!description.trim()) return
    setError(null)
    setResults(null)
    setSession(null)
    setLoading(true)

    try {
      const res = await api.post("/api/ai-discovery/start", {
        business_description: description.trim(),
        max_leads: maxLeads,
      })
      setSession(res.data)
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to start AI Discovery. Check AI_API_KEY in settings.")
    } finally {
      setLoading(false)
    }
  }

  const handleLoadSession = async (sessionId) => {
    try {
      const res = await api.get(`/api/ai-discovery/${sessionId}/status`)
      setSession(res.data)
      if (res.data.status === PHASE_COMPLETED) fetchResults(sessionId)
      window.scrollTo({ top: 0, behavior: "smooth" })
    } catch (_) {}
  }

  const handleDeleteSession = async (sessionId) => {
    try {
      await api.delete(`/api/ai-discovery/${sessionId}`)
      setSessions((prev) => prev.filter((s) => s.id !== sessionId))
      if (session?.id === sessionId) { setSession(null); setResults(null) }
    } catch (_) {}
  }

  const fillExample = () => {
    setDescription(EXAMPLE_DESCRIPTIONS[exampleIdx % EXAMPLE_DESCRIPTIONS.length])
    setExampleIdx((i) => i + 1)
    textareaRef.current?.focus()
  }

  const isRunning = session && ![PHASE_COMPLETED, PHASE_FAILED].includes(session.status)
  const progress  = session ? overallProgress(session.child_jobs) : 0

  return (
    <div className="min-h-screen" style={{ background: "#0d0e18" }}>
      {/* ── Hero Banner ── */}
      <div
        className="relative overflow-hidden px-6 py-10"
        style={{
          background: "linear-gradient(135deg, #0d0e18 0%, #111220 50%, #0f1020 100%)",
          borderBottom: "1px solid rgba(255,255,255,0.04)",
        }}
      >
        {/* Glow orbs */}
        <div
          className="absolute top-0 left-1/4 w-[400px] h-[200px] rounded-full pointer-events-none"
          style={{
            background: "radial-gradient(circle, rgba(245,158,11,0.08) 0%, transparent 70%)",
            filter: "blur(40px)",
          }}
        />
        <div
          className="absolute top-0 right-1/4 w-[300px] h-[200px] rounded-full pointer-events-none"
          style={{
            background: "radial-gradient(circle, rgba(139,92,246,0.06) 0%, transparent 70%)",
            filter: "blur(40px)",
          }}
        />

        <div className="relative max-w-[1100px] mx-auto">
          <div className="flex items-center gap-2 mb-3">
            <div
              className="w-9 h-9 rounded-xl flex items-center justify-center"
              style={{
                background: "linear-gradient(135deg, rgba(245,158,11,0.2), rgba(139,92,246,0.2))",
                border: "1px solid rgba(245,158,11,0.3)",
              }}
            >
              <Sparkles className="w-5 h-5 text-amber-400" />
            </div>
            <span
              className="text-xs font-semibold uppercase tracking-[0.2em] text-amber-400/70"
            >
              AI Discovery
            </span>
          </div>
          <h1
            className="text-3xl font-bold text-white mb-2 leading-tight"
            style={{ fontFamily: "Syne, system-ui, sans-serif" }}
          >
            Describe your business.{" "}
            <span
              style={{
                background: "linear-gradient(90deg, #f59e0b, #a78bfa)",
                WebkitBackgroundClip: "text",
                WebkitTextFillColor: "transparent",
              }}
            >
              Get real leads.
            </span>
          </h1>
          <p className="text-white/40 text-sm max-w-xl">
            AI understands your business, generates targeted search strategies, and finds
            real companies with verified contacts — automatically.
          </p>
        </div>
      </div>

      {/* ── Main Layout ── */}
      <div className="max-w-[1300px] mx-auto px-6 py-8 grid grid-cols-1 xl:grid-cols-[1fr_300px] gap-6">
        {/* LEFT — Input + Status + Results */}
        <div className="space-y-6">

          {/* ── Phase 1: Input card ── */}
          {!session && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Brain className="w-5 h-5 text-purple-400" />
                  Tell AI about your business
                </CardTitle>
              </CardHeader>
              <form onSubmit={handleStart}>
                <CardContent className="space-y-5">
                  {/* Textarea */}
                  <div>
                    <div className="flex items-center justify-between mb-1.5">
                      <label className="text-xs font-medium text-white/50">
                        Business Description <span className="text-red-400">*</span>
                      </label>
                      <button
                        type="button"
                        onClick={fillExample}
                        className="text-[11px] text-amber-400/60 hover:text-amber-400 transition-colors"
                      >
                        Try an example ↗
                      </button>
                    </div>
                    <textarea
                      ref={textareaRef}
                      value={description}
                      onChange={(e) => setDescription(e.target.value)}
                      required
                      minLength={20}
                      maxLength={3000}
                      rows={5}
                      placeholder="Describe what your business does, who your ideal customers are, their job titles, company sizes, industries, and the problem you solve for them…"
                      className="w-full rounded-xl px-4 py-3 text-sm text-white/80 placeholder:text-white/20 resize-none focus:outline-none transition-all"
                      style={{
                        background: "#0d0e18",
                        border: "1px solid rgba(255,255,255,0.08)",
                        lineHeight: "1.6",
                      }}
                      onFocus={(e) => (e.target.style.borderColor = "rgba(245,158,11,0.4)")}
                      onBlur={(e) => (e.target.style.borderColor = "rgba(255,255,255,0.08)")}
                    />
                    <div className="flex justify-end mt-1">
                      <span className="text-[10px] text-white/20">
                        {description.length}/3000
                      </span>
                    </div>
                  </div>

                  {/* Lead count selector */}
                  <div>
                    <label className="block text-xs font-medium text-white/50 mb-2">
                      How many leads do you need?
                    </label>
                    <div className="flex gap-2 flex-wrap">
                      {LEAD_COUNT_OPTIONS.map((n) => (
                        <button
                          key={n}
                          type="button"
                          onClick={() => setMaxLeads(n)}
                          className="px-4 py-2 rounded-lg text-sm font-semibold transition-all duration-150"
                          style={{
                            background:
                              maxLeads === n
                                ? "linear-gradient(135deg, rgba(245,158,11,0.2), rgba(139,92,246,0.15))"
                                : "rgba(255,255,255,0.04)",
                            border:
                              maxLeads === n
                                ? "1px solid rgba(245,158,11,0.4)"
                                : "1px solid rgba(255,255,255,0.07)",
                            color: maxLeads === n ? "#fbbf24" : "rgba(255,255,255,0.4)",
                            boxShadow: maxLeads === n ? "0 0 12px rgba(245,158,11,0.1)" : "none",
                          }}
                        >
                          {n}
                        </button>
                      ))}
                    </div>
                    <p className="text-[11px] text-white/20 mt-1.5">
                      AI will generate search strategies and divide the quota automatically.
                    </p>
                  </div>

                  {error && (
                    <Alert variant="destructive">
                      <AlertDescription>{error}</AlertDescription>
                    </Alert>
                  )}

                  <Button
                    type="submit"
                    isLoading={loading}
                    className="w-full"
                    icon={<Zap className="w-4 h-4" />}
                    style={{
                      background: "linear-gradient(135deg, #d97706, #9333ea)",
                      boxShadow: "0 4px 20px rgba(217,119,6,0.25)",
                    }}
                  >
                    {loading ? "Starting AI Discovery…" : "Discover Leads"}
                  </Button>
                </CardContent>
              </form>
            </Card>
          )}

          {/* ── Phase 2: Session status card ── */}
          {session && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-2">
                    {isRunning && <Loader2 className="w-4 h-4 animate-spin text-amber-400" />}
                    {session.status === PHASE_COMPLETED && <CheckCircle className="w-4 h-4 text-emerald-400" />}
                    {session.status === PHASE_FAILED && <AlertCircle className="w-4 h-4 text-red-400" />}
                    AI Discovery
                  </span>
                  <div className="flex items-center gap-2">
                    <Badge variant={statusVariant(session.status)}>
                      {statusLabel(session.status)}
                      {isRunning && <AnimatedDots />}
                    </Badge>
                    <button
                      onClick={() => { setSession(null); setResults(null) }}
                      className="text-[11px] text-white/30 hover:text-white/60 transition-colors"
                    >
                      ✕ New search
                    </button>
                  </div>
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-6">
                {/* Phase progress bar */}
                <PhaseBar status={session.status} />

                {/* ICP */}
                {session.icp && <IcpCard icp={session.icp} />}

                {/* Search strategies with job progress */}
                {session.strategies?.length > 0 && (
                  <StrategyChips
                    strategies={session.strategies}
                    childJobs={session.child_jobs}
                  />
                )}

                {/* Overall progress bar (discovery phase) */}
                {session.status === PHASE_DISCOVERING && (
                  <div className="space-y-1.5">
                    <div className="flex justify-between text-[11px] text-white/30">
                      <span>Discovery progress</span>
                      <span>{progress}%</span>
                    </div>
                    <div className="w-full h-1.5 rounded-full" style={{ background: "rgba(255,255,255,0.06)" }}>
                      <div
                        className="h-1.5 rounded-full transition-all duration-700"
                        style={{
                          width: `${progress}%`,
                          background: "linear-gradient(90deg, #f59e0b, #8b5cf6)",
                        }}
                      />
                    </div>
                  </div>
                )}

                {session.error_message && (
                  <Alert variant="destructive">
                    <AlertDescription>{session.error_message}</AlertDescription>
                  </Alert>
                )}

                {/* Stats row */}
                {session.leads_found > 0 && (
                  <div className="grid grid-cols-2 gap-3">
                    <StatBox label="Leads Found" value={session.leads_found} color="emerald" />
                    <StatBox label="Leads Scored" value={session.leads_scored} color="purple" />
                  </div>
                )}
              </CardContent>
            </Card>
          )}

          {/* ── Phase 3: Results ── */}
          {results && results.leads?.length > 0 && (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <h2
                  className="text-base font-semibold text-white"
                  style={{ fontFamily: "Syne, sans-serif" }}
                >
                  {results.leads_found} Qualified Lead{results.leads_found !== 1 ? "s" : ""}
                </h2>
                <Button
                  variant="outline"
                  size="sm"
                  icon={<ArrowRight className="w-3.5 h-3.5" />}
                  onClick={() => (window.location.href = "/leads")}
                >
                  View in Leads
                </Button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {results.leads.map((lead) => (
                  <AiLeadCard
                    key={lead.lead_id}
                    lead={lead}
                    onAddCampaign={(l) => (window.location.href = `/campaigns?lead=${l.lead_id}`)}
                  />
                ))}
              </div>
            </div>
          )}

          {results && results.leads?.length === 0 && session?.status === PHASE_COMPLETED && (
            <Card>
              <CardContent className="py-12 text-center space-y-3">
                <Users className="w-10 h-10 mx-auto text-white/10" />
                <p className="text-white/40 text-sm">
                  No leads were found for this search. Try a broader business description or different lead count.
                </p>
                <Button variant="outline" onClick={() => { setSession(null); setResults(null) }}>
                  Try Again
                </Button>
              </CardContent>
            </Card>
          )}
        </div>

        {/* RIGHT — Session history sidebar */}
        <div className="xl:block">
          <div
            className="rounded-xl sticky top-4"
            style={{ background: "#111220", border: "1px solid rgba(255,255,255,0.06)" }}
          >
            <div
              className="flex items-center gap-2 px-4 py-3"
              style={{ borderBottom: "1px solid rgba(255,255,255,0.05)" }}
            >
              <History className="w-4 h-4 text-white/30" />
              <span className="text-[13px] font-semibold text-white/60" style={{ fontFamily: "Syne, sans-serif" }}>
                Recent Sessions
              </span>
              <button
                onClick={fetchSessions}
                className="ml-auto text-white/20 hover:text-white/50 transition-colors"
                title="Refresh"
              >
                <RefreshCw className="w-3 h-3" />
              </button>
            </div>

            {sessions.length === 0 ? (
              <div className="p-5 text-center text-[12px] text-white/20">
                No sessions yet. Start your first discovery above.
              </div>
            ) : (
              <div className="divide-y divide-white/[0.03] max-h-[600px] overflow-y-auto">
                {sessions.map((s) => (
                  <SessionHistoryItem
                    key={s.id}
                    session={s}
                    onClick={() => handleLoadSession(s.id)}
                    onDelete={handleDeleteSession}
                  />
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

function StatBox({ label, value, color = "emerald" }) {
  const colors = {
    emerald: { bg: "rgba(34,197,94,0.06)",  border: "rgba(34,197,94,0.12)",  text: "#22c55e" },
    purple:  { bg: "rgba(139,92,246,0.06)", border: "rgba(139,92,246,0.12)", text: "#a78bfa" },
  }
  const c = colors[color] || colors.emerald
  return (
    <div
      className="rounded-xl p-3 text-center"
      style={{ background: c.bg, border: `1px solid ${c.border}` }}
    >
      <p className="text-xl font-bold" style={{ color: c.text, fontFamily: "Syne, sans-serif" }}>
        {value}
      </p>
      <p className="text-[11px] text-white/30 mt-0.5">{label}</p>
    </div>
  )
}
