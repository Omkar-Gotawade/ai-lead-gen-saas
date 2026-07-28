/**
 * AiLeadCard — Enriched lead card with four strips:
 *   Company | Contact | AI Qualification | Actions
 */
import { useState } from "react"
import {
  Mail, Linkedin, Globe, Building2, MapPin, User,
  Brain, Zap, BookOpen, ChevronDown, ChevronUp,
  PlusCircle, Send, Bookmark
} from "lucide-react"
import LeadScoreRing from "./LeadScoreRing"
import api from "../../api/axios"

export default function AiLeadCard({ lead, onSave, onAddCampaign }) {
  const [expanded, setExpanded] = useState(false)
  const [researching, setResearching] = useState(false)
  const [researchDone, setResearchDone] = useState(false)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)

  const initials = ((lead.first_name?.[0] || "") + (lead.last_name?.[0] || "")).toUpperCase() || "?"

  const handleResearch = async () => {
    if (researching || researchDone) return
    setResearching(true)
    try {
      await api.post(`/api/leads/${lead.lead_id}/research`)
      setResearchDone(true)
    } catch (e) {
      console.error("Research failed:", e)
    } finally {
      setResearching(false)
    }
  }

  const handleGenerateEmail = () => {
    window.location.href = `/leads?email=${lead.lead_id}`
  }

  const handleSave = async () => {
    if (saving || saved) return
    setSaving(true)
    try {
      onSave?.(lead)
      setSaved(true)
    } finally {
      setSaving(false)
    }
  }

  const handleAddCampaign = () => {
    onAddCampaign?.(lead)
  }

  return (
    <div
      className="rounded-xl overflow-hidden transition-all duration-200 hover:shadow-2xl group"
      style={{
        background: "#111220",
        border: "1px solid rgba(255,255,255,0.06)",
        boxShadow: "0 2px 12px rgba(0,0,0,0.3)",
      }}
    >
      {/* ── TOP: Company + Score ── */}
      <div
        className="flex items-center gap-3 px-4 py-3"
        style={{ borderBottom: "1px solid rgba(255,255,255,0.04)" }}
      >
        {/* Company logo placeholder */}
        <div
          className="w-9 h-9 rounded-lg flex items-center justify-center shrink-0 text-sm font-bold text-white/70"
          style={{ background: "rgba(255,255,255,0.05)", border: "1px solid rgba(255,255,255,0.08)" }}
        >
          {(lead.company?.[0] || "?").toUpperCase()}
        </div>

        <div className="flex-1 min-w-0">
          <p className="text-[13px] font-semibold text-white/90 truncate">
            {lead.company || "Unknown Company"}
          </p>
          <div className="flex items-center gap-2 flex-wrap">
            {lead.industry && (
              <span className="text-[11px] text-white/40">{lead.industry}</span>
            )}
            {lead.website && (
              <a
                href={lead.website.startsWith("http") ? lead.website : `https://${lead.website}`}
                target="_blank"
                rel="noopener noreferrer"
                className="flex items-center gap-0.5 text-[11px] text-blue-400/60 hover:text-blue-400 transition-colors"
              >
                <Globe className="w-2.5 h-2.5" />
                {lead.website.replace(/https?:\/\//, "")}
              </a>
            )}
          </div>
        </div>

        {/* AI Score ring */}
        <LeadScoreRing score={lead.score} size={48} />
      </div>

      {/* ── Contact strip ── */}
      <div
        className="flex items-center gap-3 px-4 py-3"
        style={{ borderBottom: "1px solid rgba(255,255,255,0.04)" }}
      >
        {/* Avatar */}
        <div
          className="w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold text-white shrink-0"
          style={{
            background: "linear-gradient(135deg, #6366f1, #8b5cf6)",
            boxShadow: "0 0 0 2px rgba(99,102,241,0.2)",
          }}
        >
          {initials}
        </div>

        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-1.5">
            <span className="text-[13px] font-medium text-white/80 truncate">
              {lead.full_name || "Unknown"}
            </span>
          </div>
          {lead.title && (
            <p className="text-[11px] text-white/40 truncate">{lead.title}</p>
          )}
          <div className="flex items-center gap-3 mt-0.5 flex-wrap">
            {lead.email && (
              <span className="flex items-center gap-1 text-[11px] text-emerald-400 font-medium">
                <Mail className="w-3 h-3" />
                {lead.email}
              </span>
            )}
            {lead.location && (
              <span className="flex items-center gap-1 text-[11px] text-white/30">
                <MapPin className="w-2.5 h-2.5" />
                {lead.location}
              </span>
            )}
          </div>
        </div>

        {lead.linkedin_url && (
          <a
            href={lead.linkedin_url}
            target="_blank"
            rel="noopener noreferrer"
            className="p-1.5 rounded-md text-white/30 hover:text-blue-400 hover:bg-blue-400/10 transition-all shrink-0"
            title="LinkedIn profile"
          >
            <Linkedin className="w-3.5 h-3.5" />
          </a>
        )}
      </div>

      {/* ── AI strip (collapsible) ── */}
      <button
        className="w-full flex items-center gap-2 px-4 py-2.5 text-left"
        style={{ borderBottom: expanded ? "1px solid rgba(255,255,255,0.04)" : "none" }}
        onClick={() => setExpanded((v) => !v)}
      >
        <Brain className="w-3.5 h-3.5 text-purple-400 shrink-0" />
        <span className="text-[11px] font-semibold text-purple-300/70 flex-1">
          AI Analysis
        </span>
        {lead.score > 0 && (
          <span
            className="text-[10px] font-bold px-1.5 py-0.5 rounded"
            style={{
              background: lead.score >= 70 ? "rgba(34,197,94,0.1)" : lead.score >= 40 ? "rgba(245,158,11,0.1)" : "rgba(239,68,68,0.1)",
              color: lead.score >= 70 ? "#22c55e" : lead.score >= 40 ? "#f59e0b" : "#ef4444",
            }}
          >
            {lead.score >= 70 ? "Strong Fit" : lead.score >= 40 ? "Good Fit" : "Weak Fit"}
          </span>
        )}
        {expanded ? (
          <ChevronUp className="w-3.5 h-3.5 text-white/20 shrink-0" />
        ) : (
          <ChevronDown className="w-3.5 h-3.5 text-white/20 shrink-0" />
        )}
      </button>

      {expanded && (
        <div
          className="px-4 pb-3 space-y-2.5"
          style={{ borderBottom: "1px solid rgba(255,255,255,0.04)" }}
        >
          {lead.reason && (
            <p className="text-[12px] text-white/60 leading-relaxed">{lead.reason}</p>
          )}

          {lead.buying_signals?.length > 0 && (
            <div>
              <p className="text-[10px] uppercase tracking-wider text-white/25 mb-1.5">Buying Signals</p>
              <div className="flex flex-wrap gap-1.5">
                {lead.buying_signals.map((signal, i) => (
                  <span
                    key={i}
                    className="px-2 py-0.5 rounded-full text-[11px] text-emerald-300"
                    style={{ background: "rgba(34,197,94,0.08)", border: "1px solid rgba(34,197,94,0.15)" }}
                  >
                    {signal}
                  </span>
                ))}
              </div>
            </div>
          )}

          {lead.outreach_angle && (
            <div
              className="p-2.5 rounded-lg text-[12px] text-white/60 leading-relaxed italic"
              style={{ background: "rgba(99,102,241,0.06)", border: "1px solid rgba(99,102,241,0.1)" }}
            >
              <span className="text-purple-400/60 not-italic text-[10px] font-semibold block mb-1">
                Outreach Angle
              </span>
              "{lead.outreach_angle}"
            </div>
          )}
        </div>
      )}

      {/* ── Action strip ── */}
      <div className="flex items-center gap-1.5 px-3 py-2.5">
        <ActionBtn
          icon={<BookOpen className="w-3.5 h-3.5" />}
          label={researchDone ? "Researched" : researching ? "Researching…" : "Research"}
          onClick={handleResearch}
          disabled={researching}
          color={researchDone ? "green" : "default"}
        />
        <ActionBtn
          icon={<Send className="w-3.5 h-3.5" />}
          label="Email"
          onClick={handleGenerateEmail}
          color="purple"
        />
        <ActionBtn
          icon={<Bookmark className="w-3.5 h-3.5" />}
          label={saved ? "Saved" : saving ? "Saving…" : "Save"}
          onClick={handleSave}
          disabled={saving || saved}
          color={saved ? "green" : "default"}
        />
        <ActionBtn
          icon={<PlusCircle className="w-3.5 h-3.5" />}
          label="Campaign"
          onClick={handleAddCampaign}
          color="amber"
        />
      </div>
    </div>
  )
}

function ActionBtn({ icon, label, onClick, disabled = false, color = "default" }) {
  const styles = {
    default: { bg: "rgba(255,255,255,0.04)", text: "rgba(255,255,255,0.5)", hover: "rgba(255,255,255,0.08)" },
    green:   { bg: "rgba(34,197,94,0.08)",   text: "#22c55e",               hover: "rgba(34,197,94,0.12)"  },
    purple:  { bg: "rgba(139,92,246,0.08)",   text: "#a78bfa",               hover: "rgba(139,92,246,0.14)" },
    amber:   { bg: "rgba(245,158,11,0.08)",   text: "#fbbf24",               hover: "rgba(245,158,11,0.14)" },
  }
  const s = styles[color] || styles.default
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className="flex items-center gap-1 px-2 py-1.5 rounded-lg text-[11px] font-medium transition-all duration-150 disabled:opacity-50"
      style={{ background: s.bg, color: s.text }}
      onMouseEnter={(e) => !disabled && (e.currentTarget.style.background = s.hover)}
      onMouseLeave={(e) => !disabled && (e.currentTarget.style.background = s.bg)}
    >
      {icon}
      {label}
    </button>
  )
}
