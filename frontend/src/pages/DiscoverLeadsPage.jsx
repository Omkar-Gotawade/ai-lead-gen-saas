import { useState, useEffect, useRef } from "react"
import {
  Search, MapPin, Briefcase, Globe, Clock,
  CheckCircle, AlertCircle, Loader2, ArrowRight,
  History, Building2, User, ChevronDown, ChevronUp,
  Zap, Square, Users, Mail, ShieldCheck
} from "lucide-react"
import api from "../api/axios"
import Button from "../components/ui/Button"
import Input from "../components/ui/Input"
import { Card, CardHeader, CardTitle, CardContent, CardFooter } from "../components/ui/Card"
import Badge from "../components/ui/Badge"
import { Alert, AlertDescription } from "../components/ui/Alert"
import CompanyCard from "../components/CompanyCard"

// ─── Progress step labels ───────────────────────────────────────────────────
const PROGRESS_STEPS = [
  { label: "Searching Companies…",     icon: Search },
  { label: "Reading Websites…",        icon: Globe },
  { label: "Finding Decision Makers…", icon: Users },
  { label: "Finding Contacts…",        icon: Mail },
  { label: "Verifying Emails…",        icon: ShieldCheck },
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
            <div className="flex flex-col items-center shrink-0" style={{ minWidth: 56 }}>
              <div
                className="w-7 h-7 rounded-full flex items-center justify-center transition-all duration-300"
                style={{
                  background: done    ? "rgba(245,158,11,0.15)"
                    : current ? "linear-gradient(135deg,#d97706,#f59e0b)"
                    : "var(--surface-1)",
                  border: done    ? "2px solid rgba(245,158,11,0.6)"
                    : current ? "none"
                    : "2px solid var(--border-subtle)",
                }}
              >
                {done ? (
                  <CheckCircle className="w-3.5 h-3.5" style={{ color: "#f59e0b" }} />
                ) : current ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-white" />
                ) : (
                  <StepIcon className="w-3 h-3" style={{ color: "var(--ink-400)" }} />
                )}
              </div>
              <span
                className="text-[9px] mt-1 text-center leading-tight px-0.5"
                style={{
                  color: current ? "var(--ink-900)" : done ? "var(--brand-600)" : "var(--ink-400)",
                  maxWidth: 56,
                }}
              >
                {step.label.replace("…", "")}
              </span>
            </div>
            {i < PROGRESS_STEPS.length - 1 && (
              <div
                className="flex-1 h-px mt-3.5 mx-0.5 transition-all duration-500"
                style={{ background: done ? "var(--brand-200)" : "var(--border-subtle)" }}
              />
            )}
          </div>
        )
      })}
    </div>
  )
}

// ─── Skeleton card ──────────────────────────────────────────────────────────
function SkeletonCard() {
  return (
    <div
      className="rounded-xl p-5 animate-pulse"
      style={{ background: "var(--surface-0)", border: "1px solid var(--border-subtle)" }}
    >
      <div className="flex items-start gap-4">
        <div className="w-12 h-12 rounded-lg" style={{ background: "var(--surface-2)" }} />
        <div className="flex-1 space-y-2">
          <div className="h-4 rounded w-2/3" style={{ background: "var(--surface-2)" }} />
          <div className="h-3 rounded w-1/3" style={{ background: "var(--surface-1)" }} />
          <div className="flex gap-2">
            <div className="h-5 rounded w-16" style={{ background: "var(--surface-1)" }} />
            <div className="h-5 rounded w-20" style={{ background: "var(--surface-1)" }} />
          </div>
          <div className="h-3 rounded w-full" style={{ background: "var(--surface-1)" }} />
        </div>
      </div>
      <div
        className="mt-4 pt-3 flex items-center gap-3"
        style={{ borderTop: "1px solid var(--border-subtle)" }}
      >
        <div className="w-8 h-8 rounded-full" style={{ background: "var(--surface-2)" }} />
        <div className="flex-1 space-y-1">
          <div className="h-3 rounded w-1/3" style={{ background: "var(--surface-2)" }} />
          <div className="h-3 rounded w-1/4" style={{ background: "var(--surface-1)" }} />
        </div>
      </div>
    </div>
  )
}

// ─── Status helper ──────────────────────────────────────────────────────────
const statusVariant = (s) =>
  s === "completed" ? "success"
    : s === "failed" ? "destructive"
    : s === "cancelled" ? "secondary"
    : s === "running" ? "default"
    : "secondary"

// ─── Main page ──────────────────────────────────────────────────────────────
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
  const pollRef = useRef(null)

  // ── Poll job status ────────────────────────────────────────────────────────
  useEffect(() => {
    if (!currentJob) return
    pollRef.current = setInterval(async () => {
      try {
        const res = await api.get(`/api/lead-discovery/${currentJob.id}`)
        setJobStatus(res.data)

        // Fetch company cards while running or when newly completed
        const shouldFetchCards = [
          "running", "completed", "pending"
        ].includes(res.data.job.status)

        if (shouldFetchCards) {
          try {
            const cardRes = await api.get(`/api/lead-discovery/${currentJob.id}/companies`)
            if (cardRes.data && cardRes.data.length > 0) {
              setCompanyCards(cardRes.data)
            }
          } catch (_) {}
        }

        if (["completed", "failed", "cancelled"].includes(res.data.job.status)) {
          clearInterval(pollRef.current)
          setLoading(false)
          setStopping(false)
          fetchRecentJobs()
        }
      } catch (err) {
        console.error("Poll error:", err)
      }
    }, 3000)
    return () => clearInterval(pollRef.current)
  }, [currentJob])

  useEffect(() => { fetchRecentJobs() }, [])

  const fetchRecentJobs = async () => {
    try {
      const res = await api.get("/api/lead-discovery/", { params: { limit: 10 } })
      setRecentJobs(res.data)
    } catch (_) {}
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError(null)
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
      // Load company cards for this job
      try {
        const cardRes = await api.get(`/api/lead-discovery/${jobId}/companies`)
        setCompanyCards(cardRes.data || [])
      } catch (_) { setCompanyCards([]) }
      window.scrollTo({ top: 0, behavior: "smooth" })
    } catch (_) { setError("Failed to load job details") }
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

  // Determine progress label from error_message (used as status text during run)
  const progressLabel = jobStatus?.job?.status === "running"
    ? (jobStatus?.job?.error_message || "Searching Companies…")
    : null

  const isRunning = jobStatus?.job?.status === "running" || jobStatus?.job?.status === "pending"
  const jobDone = ["completed", "failed", "cancelled"].includes(jobStatus?.job?.status || "")

  return (
    <div className="p-6 space-y-5 max-w-[1400px] mx-auto">
      <div>
        <h1 className="page-title">Discover Leads</h1>
        <p className="page-subtitle mt-0.5">
          Find companies and decision makers using Keyword Search
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* ── Search form ────────────────────────────────────────────── */}
        <div className="lg:col-span-2 space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Search className="w-5 h-5 text-blue-600" />
                Start New Discovery
              </CardTitle>
            </CardHeader>
            <form onSubmit={handleSubmit}>
              <CardContent className="space-y-4">
                <Input
                  label="Search Keywords *"
                  name="keywords"
                  value={formData.keywords}
                  onChange={handleChange}
                  placeholder='e.g. "AI Marketing Agency" or "Architecture firms India"'
                  required
                  icon={<Search className="w-4 h-4" />}
                />
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <Input
                    label="Location (optional)"
                    name="location"
                    value={formData.location}
                    onChange={handleChange}
                    placeholder="e.g. India, New York, London"
                    icon={<MapPin className="w-4 h-4" />}
                  />
                  <Input
                    label="Industry (optional)"
                    name="industry"
                    value={formData.industry}
                    onChange={handleChange}
                    placeholder="e.g. SaaS, Fintech, E-commerce"
                    icon={<Briefcase className="w-4 h-4" />}
                  />
                </div>

                <button
                  type="button"
                  onClick={() => setShowAdvanced(!showAdvanced)}
                  className="flex items-center gap-1.5 text-sm text-brand-600 hover:text-brand-700 font-medium transition-colors"
                >
                  {showAdvanced ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                  {showAdvanced ? "Hide" : "Show"} advanced filters
                </button>

                {showAdvanced && (
                  <div className="pt-1 border-t border-[var(--border-subtle)]">
                    <Input
                      label="Max Results"
                      type="number"
                      name="max_results"
                      value={formData.max_results}
                      onChange={handleChange}
                      min="1"
                      max="100"
                    />
                  </div>
                )}
              </CardContent>
              <CardFooter className="flex flex-col gap-3">
                <Button type="submit" isLoading={loading} className="w-full" icon={<Zap className="w-4 h-4" />}>
                  {loading ? "Searching for companies…" : "Find Companies & Decision Makers"}
                </Button>
                <p className="text-xs text-ink-400 text-center">
                  Apify Google Maps → Website Crawl → LinkedIn Decision Maker Discovery
                </p>
              </CardFooter>
            </form>
          </Card>

          {error && (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          {/* ── Job status card ──────────────────────────────────────── */}
          {jobStatus && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center justify-between">
                  <span className="flex items-center gap-2">
                    {isRunning && <Loader2 className="w-4 h-4 animate-spin text-blue-600" />}
                    {jobStatus.job.status === "completed" && <CheckCircle className="w-4 h-4 text-green-600" />}
                    {jobStatus.job.status === "failed" && <AlertCircle className="w-4 h-4 text-red-600" />}
                    {jobStatus.job.status === "cancelled" && <Square className="w-4 h-4 text-ink-400" />}
                    Discovery Progress
                  </span>
                  <div className="flex items-center gap-2">
                    {isRunning && (
                      <button
                        id="stop-discovery-btn"
                        onClick={handleStop}
                        disabled={stopping}
                        className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border border-red-300 text-red-600 bg-red-50 hover:bg-red-100 active:scale-95 transition-all disabled:opacity-60 disabled:cursor-not-allowed"
                      >
                        {stopping
                          ? <Loader2 className="w-3 h-3 animate-spin" />
                          : <Square className="w-3 h-3 fill-red-500" />}
                        {stopping ? "Stopping…" : "Stop"}
                      </button>
                    )}
                    <Badge variant={statusVariant(jobStatus.job.status)} className="capitalize">
                      {jobStatus.job.status}
                    </Badge>
                  </div>
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-5">
                {/* Stats */}
                <div className="grid grid-cols-3 gap-3">
                  <div className="p-3 rounded-lg" style={{ background: "var(--surface-1)" }}>
                    <p className="text-xs mb-1" style={{ color: "var(--ink-500)" }}>Companies Found</p>
                    <p className="font-semibold text-lg" style={{ color: "var(--ink-900)" }}>
                      {jobStatus.job.domains_found}
                    </p>
                  </div>
                  <div className="p-3 rounded-lg" style={{ background: "var(--surface-1)" }}>
                    <p className="text-xs mb-1" style={{ color: "var(--ink-500)" }}>Websites Read</p>
                    <p className="font-semibold text-lg" style={{ color: "var(--ink-900)" }}>
                      {jobStatus.job.domains_crawled}
                    </p>
                  </div>
                  <div className="p-3 rounded-lg" style={{ background: "rgba(16,185,129,0.1)", border: "1px solid rgba(16,185,129,0.2)" }}>
                    <p className="text-xs mb-1" style={{ color: "#10b981" }}>Leads Saved</p>
                    <p className="font-semibold text-lg" style={{ color: "#10b981" }}>
                      {jobStatus.job.leads_created}
                    </p>
                  </div>
                </div>

                {/* Progress steps (during run) */}
                {isRunning && progressLabel && (
                  <div className="pt-2">
                    <ProgressStepIndicator currentLabel={progressLabel} />
                  </div>
                )}

                {/* Progress bar — step-based, not domain-percent based */}
                {isRunning && (
                  <div className="space-y-1.5">
                    <div className="flex justify-between text-xs" style={{ color: "var(--ink-500)" }}>
                      <span>Progress</span>
                      <span>{progressLabel ? "In progress…" : "Starting…"}</span>
                    </div>
                    <div className="w-full rounded-full h-1.5" style={{ background: "var(--surface-2)" }}>
                      <div
                        className="h-1.5 rounded-full transition-all duration-700"
                        style={{
                          width: (() => {
                            const label = (progressLabel || "").toLowerCase()
                            if (label.includes("preparing") || label.includes("saving")) return "95%"
                            if (label.includes("verif")) return "80%"
                            if (label.includes("contact")) return "65%"
                            if (label.includes("decision")) return "45%"
                            if (label.includes("reading") || label.includes("crawl")) return "30%"
                            if (label.includes("search") || label.includes("compan")) return "15%"
                            return "5%"
                          })(),
                          background: "linear-gradient(90deg,#7c83fd,#c084fc)",
                        }}
                      />
                    </div>
                  </div>
                )}

                {/* Company cards grid — visible while running (progressive) AND after completion */}
                {companyCards.length > 0 ? (
                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="text-sm font-semibold" style={{ color: "var(--ink-900)" }}>
                        Companies ({companyCards.length})
                      </h3>
                      {companyCards.length > 0 && (
                        <div className="flex gap-3 text-xs" style={{ color: "var(--ink-500)" }}>
                          <span>{companyCards.filter(c => c.decision_maker?.name).length} with DM</span>
                          {jobDone && (
                            <>
                              <span>·</span>
                              <span style={{ color: "#10b981" }}>{companyCards.filter(c => c.best_email).length} emails found</span>
                            </>
                          )}
                        </div>
                      )}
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
                  /* Skeleton loaders while running and no cards yet */
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {[1, 2, 3, 4].map((i) => <SkeletonCard key={i} />)}
                  </div>
                ) : null}

                {jobStatus.job.status === "completed" && jobStatus.job.leads_created > 0 && (
                  <div className="flex justify-end pt-2">
                    <Button
                      variant="success"
                      onClick={() => (window.location.href = "/leads")}
                      icon={<ArrowRight className="w-4 h-4" />}
                    >
                      View {jobStatus.job.leads_created} Leads
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          )}
        </div>

        {/* ── Recent jobs sidebar ──────────────────────────────────── */}
        <div className="lg:col-span-1">
          <Card className="h-full sticky top-4">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <History className="w-4 h-4 text-ink-400" />
                Recent Jobs
              </CardTitle>
            </CardHeader>
            <CardContent className="p-0">
              {recentJobs.length === 0 ? (
                <div className="p-6 text-center text-ink-400 text-sm">
                  No discovery jobs yet. Start one above!
                </div>
              ) : (
                <div className="divide-y divide-[var(--border-subtle)]">
                  {recentJobs.map((job) => (
                    <button
                      key={job.id}
                      className="w-full text-left p-4 hover:bg-brand-50 transition-colors focus:outline-none"
                      onClick={() => handleViewJob(job.id)}
                    >
                      <div className="flex justify-between items-start mb-1">
                        <span
                          className="font-medium text-sm truncate max-w-[130px]"
                          style={{ color: "var(--ink-900)" }}
                          title={job.keywords}
                        >
                          {job.keywords}
                        </span>
                        <Badge variant={statusVariant(job.status)} size="xs" className="capitalize">
                          {job.status}
                        </Badge>
                      </div>
                      <div className="flex justify-between items-end">
                        <div className="text-xs" style={{ color: "var(--ink-500)" }}>
                          <div className="flex items-center gap-1 mb-0.5">
                            <Clock className="w-3 h-3" />
                            {new Date(job.created_at).toLocaleDateString()}
                          </div>
                          {job.location && (
                            <div className="truncate max-w-[100px]">{job.location}</div>
                          )}
                        </div>
                        <span className="text-xs font-semibold" style={{ color: "#10b981" }}>
                          {job.domains_found} companies
                        </span>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  )
}
