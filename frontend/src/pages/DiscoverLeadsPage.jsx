import { useState, useEffect, useRef } from "react"
import {
  Search, MapPin, Briefcase, Globe, Clock,
  CheckCircle, AlertCircle, Loader2, ArrowRight,
  History, Building2, User, ChevronDown, ChevronUp,
  Zap, Square, Users, CheckCircle2,
  Sparkles, Layers
} from "lucide-react"
import api from "../api/axios"
import { Button, Input, Badge, Alert, AlertDescription, EmptyState, ConfirmDialog } from "../components/ui"
import CompanyCard from "../components/CompanyCard"

// ─── Progress step labels ───────────────────────────────────────────────────
const PROGRESS_STEPS = [
  { label: "Searching Companies…",     icon: Search },
  { label: "Reading Websites…",        icon: Globe },
  { label: "Finding Decision Makers & Emails…", icon: Users },
  { label: "Preparing Results…",       icon: Zap },
]

function ProgressStepIndicator({ currentLabel }) {
  const idx = PROGRESS_STEPS.findIndex((s) => s.label === currentLabel)
  const active = idx >= 0 ? idx : 0
  return (
    <div className="flex items-start gap-0 w-full overflow-x-auto pb-1">
      {PROGRESS_STEPS.map((step, i) => {
        const StepIcon = step.icon
        const done    = i < active
        const current = i === active
        return (
          <div key={step.label} className="flex items-start flex-1 min-w-0">
            <div className="flex flex-col items-center shrink-0 min-w-[56px]">
              <div
                className={`w-7 h-7 rounded-xl flex items-center justify-center transition-all duration-300 ${
                  done 
                    ? "bg-emerald-500/10 text-emerald-600 border border-emerald-500/30" 
                    : current 
                    ? "bg-brand-500 text-white shadow-md" 
                    : "bg-surface-2 text-ink-400 border border-border-subtle"
                }`}
              >
                {done ? (
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
                ) : current ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-white" />
                ) : (
                  <StepIcon className="w-3 h-3 text-ink-400" />
                )}
              </div>
              <span
                className={`text-[9px] mt-1 text-center leading-tight px-0.5 max-w-[56px] font-medium ${
                  current ? "text-ink-900 font-bold" : done ? "text-emerald-600 font-semibold" : "text-ink-400"
                }`}
              >
                {step.label.replace("…", "")}
              </span>
            </div>
            {i < PROGRESS_STEPS.length - 1 && (
              <div
                className={`flex-1 h-px mt-3.5 mx-0.5 transition-all duration-500 ${
                  done ? "bg-emerald-500/40" : "bg-border-subtle"
                }`}
              />
            )}
          </div>
        )
      })}
    </div>
  )
}

function SkeletonCard() {
  return (
    <div className="glass-card rounded-3xl p-5 animate-pulse space-y-4">
      <div className="flex items-start gap-4">
        <div className="w-12 h-12 rounded-2xl bg-surface-2" />
        <div className="flex-1 space-y-2">
          <div className="h-4 rounded-lg w-2/3 bg-surface-2" />
          <div className="h-3 rounded-lg w-1/3 bg-surface-2" />
        </div>
      </div>
      <div className="h-10 rounded-2xl bg-surface-2" />
    </div>
  )
}

const statusVariant = (s) =>
  s === "completed" ? "success"
    : s === "failed" ? "destructive"
    : s === "cancelled" ? "secondary"
    : s === "running" ? "info"
    : "secondary"

export default function DiscoverLeadsPage() {
  const [formData, setFormData] = useState({
    keywords: "", location: "", industry: "", max_results: 25,
  })
  const [loading, setLoading] = useState(false)
  const [stopping, setStopping] = useState(false)
  const [currentJob, setCurrentJob] = useState(null)
  const [jobStatus, setJobStatus] = useState(null)
  const [companyCards, setCompanyCards] = useState([])
  const [error, setError] = useState(null)
  const [recentJobs, setRecentJobs] = useState([])
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [savingIds, setSavingIds] = useState(new Set())
  const [showStartConfirm, setShowStartConfirm] = useState(false)
  const [showStopConfirm, setShowStopConfirm] = useState(false)
  const pollRef = useRef(null)

  useEffect(() => {
    if (!currentJob) return
    pollRef.current = setInterval(async () => {
      try {
        const res = await api.get(`/api/lead-discovery/${currentJob.id}`)
        setJobStatus(res.data)

        const shouldFetchCards = [
          "running", "completed", "pending"
        ].includes(res.data.job.status)

        if (shouldFetchCards) {
          try {
            const cardRes = await api.get(`/api/lead-discovery/${currentJob.id}/companies`)
            if (cardRes.data && cardRes.data.length > 0) {
              setCompanyCards(cardRes.data)
            }
          } catch (err) {
            setError(err.response?.data?.detail || "Could not refresh discovered companies. Discovery is still running.")
          }
        }

        if (["completed", "failed", "cancelled"].includes(res.data.job.status)) {
          clearInterval(pollRef.current)
          setLoading(false)
          setStopping(false)
          fetchRecentJobs()
        }
      } catch (err) {
        setError(err.response?.data?.detail || "Connection interrupted while checking discovery progress. Retrying automatically.")
      }
    }, 3000)
    return () => clearInterval(pollRef.current)
  }, [currentJob])

  useEffect(() => { fetchRecentJobs() }, [])

  const fetchRecentJobs = async () => {
    try {
      const res = await api.get("/api/lead-discovery/", { params: { limit: 10 } })
      setRecentJobs(res.data)
    } catch (err) {
      setError(err.response?.data?.detail || "Could not load recent discovery runs.")
    }
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError(null)
    if (!formData.keywords.trim()) {
      setError("Enter a company type, role, or industry to start discovery.")
      return
    }
    setShowStartConfirm(true)
  }

  const handleStartDiscovery = async () => {
    if (loading) return
    setLoading(true)
    setJobStatus(null)
    setCompanyCards([])
    try {
      const payload = { ...formData, pipeline: "keyword" }
      Object.keys(payload).forEach((k) => {
        if (payload[k] === "" || payload[k] === null) delete payload[k]
      })
      const res = await api.post("/api/lead-discovery/start", payload)
      setCurrentJob(res.data)
      setJobStatus({ job: res.data, discovered_domains: [], progress_percent: 0 })
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to start lead discovery")
      setLoading(false)
    } finally {
      setShowStartConfirm(false)
    }
  }

  const handleStop = async () => {
    if (!currentJob || stopping) return
    setStopping(true)
    try {
      const res = await api.post(`/api/lead-discovery/${currentJob.id}/cancel`)
      setJobStatus((prev) => prev ? { ...prev, job: res.data } : prev)
      clearInterval(pollRef.current)
      setLoading(false)
      setShowStopConfirm(false)
      fetchRecentJobs()
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to stop discovery")
      setStopping(false)
    }
  }

  const handleChange = (e) => setFormData({ ...formData, [e.target.name]: e.target.value })

  const handleViewJob = async (jobId) => {
    try {
      const res = await api.get(`/api/lead-discovery/${jobId}`)
      setCurrentJob(res.data.job)
      setJobStatus(res.data)
      try {
        const cardRes = await api.get(`/api/lead-discovery/${jobId}/companies`)
        setCompanyCards(cardRes.data || [])
      } catch (err) {
        setCompanyCards([])
        setError(err.response?.data?.detail || "Could not load discovered companies for this run.")
      }
      window.scrollTo({ top: 0, behavior: "smooth" })
    } catch (err) {
      setError(err.response?.data?.detail || "Could not load this discovery run. Try again.")
    }
  }

  const handleSaveLead = async (company) => {
    if (!currentJob) return
    setSavingIds((prev) => new Set([...prev, company.id]))
    try {
      await api.post(`/api/lead-discovery/${currentJob.id}/save-lead`, {
        discovered_domain_id: company.id,
      })
      fetchRecentJobs()
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to save lead")
    } finally {
      setSavingIds((prev) => { const s = new Set(prev); s.delete(company.id); return s })
    }
  }

  const progressLabel = jobStatus?.job?.status === "running"
    ? (jobStatus?.job?.error_message || "Searching Companies…")
    : null

  const isRunning = jobStatus?.job?.status === "running" || jobStatus?.job?.status === "pending"
  const jobDone = ["completed", "failed", "cancelled"].includes(jobStatus?.job?.status || "")

  return (
    <div className="p-6 md:p-8 max-w-7xl mx-auto space-y-8 animate-in fade-in duration-300">

      {/* ── Page Header ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-bold text-brand-600 uppercase tracking-wider">
              Autonomous Prospecting
            </span>
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
            <span className="text-xs text-ink-400 font-medium">Live Web Crawler</span>
          </div>
          <h1 className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
            AI Lead Discovery
          </h1>
          <p className="text-sm text-ink-500 mt-1">
            Discover target companies, crawl website intelligence, and extract verified C-level executives automatically.
          </p>
        </div>
      </div>

      {/* ── Main Studio Grid ── */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
        
        {/* Left: Discovery Search Studio (8 Cols) */}
        <div className="lg:col-span-8 space-y-6">
          <div className="glass-card rounded-3xl p-6 space-y-5">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-2xl bg-brand-500/10 text-brand-600 flex items-center justify-center shrink-0">
                <Search className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-display font-bold text-ink-900 text-base">
                  Launch Company Discovery Query
                </h3>
                <p className="text-xs text-ink-400">Search keywords across geographic regions and verticals</p>
              </div>
            </div>

            <form onSubmit={handleSubmit} className="space-y-4">
              <Input
                label="Target Search Keywords *"
                name="keywords"
                value={formData.keywords}
                onChange={handleChange}
                placeholder='e.g. "B2B SaaS companies" or "Architecture firms London"'
                required
              />

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <Input
                  label="Target Geographic Location (Optional)"
                  name="location"
                  value={formData.location}
                  onChange={handleChange}
                  placeholder="e.g. California, London, Singapore"
                />
                <Input
                  label="Industry Vertical (Optional)"
                  name="industry"
                  value={formData.industry}
                  onChange={handleChange}
                  placeholder="e.g. Fintech, Healthcare, Logistics"
                />
              </div>

              <div className="pt-2 border-t border-border-subtle flex items-center justify-between">
                <button
                  type="button"
                  onClick={() => setShowAdvanced(!showAdvanced)}
                  className="text-xs text-ink-500 hover:text-brand-600 font-semibold flex items-center gap-1 transition-colors"
                >
                  {showAdvanced ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                  {showAdvanced ? "Hide Advanced" : "Advanced Settings"}
                </button>

                {showAdvanced && (
                  <div className="w-32">
                    <Input
                      label="Max Accounts"
                      type="number"
                      name="max_results"
                      value={formData.max_results}
                      onChange={handleChange}
                      min="1"
                      max="100"
                    />
                  </div>
                )}
              </div>

              <button
                type="submit"
                disabled={loading}
                className="w-full py-3 rounded-xl bg-brand-500 hover:bg-brand-600 btn-primary-glow text-white font-bold text-xs flex items-center justify-center gap-2 transition-all shadow-md active:scale-[0.98] disabled:opacity-50"
              >
                {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Zap className="w-4 h-4" />}
                <span>{loading ? "Searching & Crawling Web..." : "Find Companies & Decision Makers"}</span>
              </button>
              <p className="text-[11px] text-ink-400">
                Searches use your configured discovery services and may consume API credits. Only prospects you save are added to your lead list.
              </p>
            </form>
          </div>

          {error && (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          <ConfirmDialog
            isOpen={showStartConfirm}
            onCancel={() => setShowStartConfirm(false)}
            onConfirm={handleStartDiscovery}
            title="Start a real prospect search?"
            message="This starts a search using your configured discovery integrations and may consume API credits. Prospects are added to your account only when you choose Save Lead."
            confirmLabel="Start discovery"
            variant="primary"
            loading={loading}
          />
          <ConfirmDialog
            isOpen={showStopConfirm}
            onCancel={() => setShowStopConfirm(false)}
            onConfirm={handleStop}
            title="Stop this discovery run?"
            message="The live search will be cancelled. Results already found may remain available, but unfinished work will not continue."
            confirmLabel="Stop discovery"
            variant="danger"
            loading={stopping}
          />

          {/* ── Live Progress & Results ── */}
          {jobStatus && (
            <div className="glass-card rounded-3xl p-6 space-y-6">
              <div className="flex items-center justify-between pb-3 border-b border-border-subtle">
                <div className="flex items-center gap-2.5">
                  {isRunning && <Loader2 className="w-4 h-4 animate-spin text-brand-600" />}
                  {jobStatus.job.status === "completed" && <CheckCircle2 className="w-4 h-4 text-emerald-500" />}
                  {jobStatus.job.status === "failed" && <AlertCircle className="w-4 h-4 text-red-500" />}
                  <h3 className="font-display font-bold text-ink-900 text-sm">
                    Discovery Pipeline Status
                  </h3>
                </div>

                <div className="flex items-center gap-2">
                  {isRunning && (
                    <button
                      onClick={() => setShowStopConfirm(true)}
                      disabled={stopping}
                      className="px-3 py-1 rounded-xl text-xs font-bold text-red-600 bg-red-500/10 hover:bg-red-500/20 transition-colors"
                    >
                      {stopping ? "Stopping..." : "Stop Discovery"}
                    </button>
                  )}
                  <span className="px-2.5 py-0.5 rounded-full bg-surface-2 text-ink-700 font-bold text-[10px] uppercase">
                    {jobStatus.job.status}
                  </span>
                </div>
              </div>

              {/* Progress Step Indicator */}
              {isRunning && progressLabel && (
                <div className="pt-1">
                  <ProgressStepIndicator currentLabel={progressLabel} />
                </div>
              )}

              {/* Discovered Cards */}
              {companyCards.length > 0 ? (
                <div className="space-y-4 pt-2">
                  <div className="flex items-center justify-between">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-ink-500">
                      Discovered Companies ({companyCards.length})
                    </h4>
                    <span className="text-xs text-emerald-600 font-semibold">
                      {companyCards.filter(c => c.best_email).length} Validated Contacts
                    </span>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {companyCards.map((company) => (
                      <CompanyCard
                        key={company.id}
                        company={company}
                        onSave={handleSaveLead}
                        saving={savingIds.has(company.id)}
                        onAddToCampaign={() => window.location.href = '/campaigns'}
                      />
                    ))}
                  </div>
                </div>
              ) : isRunning ? (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {[1, 2, 3, 4].map((i) => <SkeletonCard key={i} />)}
                </div>
              ) : jobDone ? (
                <div className="flex flex-col items-center justify-center py-10 text-center gap-3">
                  <div className="w-12 h-12 rounded-2xl bg-surface-2 flex items-center justify-center">
                    <Search className="w-5 h-5 text-ink-400" />
                  </div>
                  <p className="text-sm font-bold text-ink-700">No companies found</p>
                  <p className="text-xs text-ink-400 max-w-xs">
                    {jobStatus?.job?.error_message
                      ? jobStatus.job.error_message
                      : "The search returned no results for these keywords. Try broader terms, a different location, or a different industry."}
                  </p>
                </div>
              ) : null}
            </div>
          )}
        </div>

        {/* Right: Recent Jobs Roster (4 Cols) */}
        <div className="lg:col-span-4 space-y-6">
          <div className="glass-card rounded-3xl p-6 space-y-4">
            <div className="flex items-center gap-2">
              <History className="w-4 h-4 text-brand-600" />
              <h3 className="font-display font-bold text-ink-900 text-sm">
                Recent Discovery Runs
              </h3>
            </div>

            {recentJobs.length === 0 ? (
              <p className="text-xs text-ink-400 py-6 text-center">
                No past discovery runs. Launch your first query above!
              </p>
            ) : (
              <div className="space-y-2.5">
                {recentJobs.map((job) => (
                  <button
                    key={job.id}
                    onClick={() => handleViewJob(job.id)}
                    className="w-full text-left p-3.5 rounded-2xl bg-surface-1 hover:bg-surface-2 border border-border-subtle group transition-all"
                  >
                    <div className="flex items-start justify-between gap-2 mb-1">
                      <p className="text-xs font-bold text-ink-900 group-hover:text-brand-600 transition-colors truncate max-w-[140px]">
                        {job.keywords}
                      </p>
                      <Badge variant={statusVariant(job.status)} size="xs" className="uppercase">
                        {job.status}
                      </Badge>
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-ink-400">
                      <span>{new Date(job.created_at).toLocaleDateString()}</span>
                      <span className="font-bold text-ink-700">{job.domains_found || 0} Companies</span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

      </div>

    </div>
  )
}
