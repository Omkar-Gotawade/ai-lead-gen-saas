/**
 * StrategyChips — Renders each AI-generated search strategy as a collapsible chip.
 */
import { useState } from "react"
import { Search, ChevronDown, ChevronUp, MapPin, Briefcase, User } from "lucide-react"

export default function StrategyChips({ strategies = [], childJobs = [] }) {
  if (!strategies.length) return null

  // Map job statuses by index
  const jobByIndex = Object.fromEntries(childJobs.map((j, i) => [i, j]))

  return (
    <div className="space-y-2">
      <p className="text-[10px] font-semibold uppercase tracking-widest text-white/30">
        Search Strategies ({strategies.length})
      </p>
      <div className="space-y-1.5">
        {strategies.map((strategy, i) => (
          <StrategyChip key={i} strategy={strategy} job={jobByIndex[i]} index={i} />
        ))}
      </div>
    </div>
  )
}

function StrategyChip({ strategy, job, index }) {
  const [open, setOpen] = useState(false)

  const statusColor =
    job?.status === "completed"
      ? "#22c55e"
      : job?.status === "running"
      ? "#f59e0b"
      : job?.status === "failed"
      ? "#ef4444"
      : "#6b7280"

  return (
    <div
      className="rounded-lg overflow-hidden transition-all duration-200"
      style={{ background: "#13141f", border: "1px solid rgba(255,255,255,0.06)" }}
    >
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center gap-3 px-3 py-2.5 text-left"
      >
        {/* Status dot */}
        <span
          className="w-2 h-2 rounded-full shrink-0"
          style={{ background: statusColor, boxShadow: `0 0 6px ${statusColor}` }}
        />

        {/* Keywords */}
        <div className="flex-1 min-w-0">
          <span className="text-[13px] font-medium text-white/80 truncate block">
            {strategy.keywords}
          </span>
          {job && (
            <span className="text-[11px]" style={{ color: statusColor }}>
              {job.status === "completed"
                ? `${job.leads_created} leads found`
                : job.status === "running"
                ? "Searching…"
                : job.status === "failed"
                ? "Failed"
                : "Pending"}
            </span>
          )}
        </div>

        {/* Strategy index */}
        <span className="text-[10px] text-white/20 shrink-0">#{index + 1}</span>
        {open ? (
          <ChevronUp className="w-3.5 h-3.5 text-white/30 shrink-0" />
        ) : (
          <ChevronDown className="w-3.5 h-3.5 text-white/30 shrink-0" />
        )}
      </button>

      {open && (
        <div
          className="px-3 pb-3 space-y-2"
          style={{ borderTop: "1px solid rgba(255,255,255,0.04)" }}
        >
          {strategy.rationale && (
            <p className="text-xs text-white/50 pt-2 leading-relaxed">{strategy.rationale}</p>
          )}
          <div className="flex flex-wrap gap-2 pt-1">
            {strategy.location && (
              <MetaPill icon={<MapPin className="w-3 h-3" />} label={strategy.location} />
            )}
            {strategy.industry && (
              <MetaPill icon={<Briefcase className="w-3 h-3" />} label={strategy.industry} />
            )}
            {strategy.job_title && (
              <MetaPill icon={<User className="w-3 h-3" />} label={strategy.job_title} />
            )}
            {strategy.seniority && (
              <MetaPill icon={<Search className="w-3 h-3" />} label={strategy.seniority} />
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function MetaPill({ icon, label }) {
  return (
    <span
      className="flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] text-white/50"
      style={{ background: "rgba(255,255,255,0.04)", border: "1px solid rgba(255,255,255,0.07)" }}
    >
      {icon}
      {label}
    </span>
  )
}
