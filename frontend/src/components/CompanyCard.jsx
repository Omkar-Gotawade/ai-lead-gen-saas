import { useState } from "react"
import {
  Globe, MapPin, Users, Building2, Linkedin,
  Mail, Phone, Bookmark, ChevronDown, ChevronUp,
  ExternalLink, AlertCircle, CheckCircle, ShieldCheck,
  ShieldAlert, ShieldX, HelpCircle, Zap, PlusCircle,
  Copy, Check
} from "lucide-react"
import Badge from "./ui/Badge"
import Button from "./ui/Button"

const EMAIL_STATUS_CONFIG = {
  VALID: {
    label: "Valid",
    color: "#10b981",
    bg: "rgba(16,185,129,0.12)",
    border: "rgba(16,185,129,0.25)",
    Icon: CheckCircle,
  },
  RISKY: {
    label: "Risky",
    color: "#f59e0b",
    bg: "rgba(245,158,11,0.12)",
    border: "rgba(245,158,11,0.25)",
    Icon: ShieldAlert,
  },
  INVALID: {
    label: "Invalid",
    color: "#ef4444",
    bg: "rgba(239,68,68,0.1)",
    border: "rgba(239,68,68,0.2)",
    Icon: ShieldX,
  },
  REJECTED: {
    label: "Rejected",
    color: "#ef4444",
    bg: "rgba(239,68,68,0.1)",
    border: "rgba(239,68,68,0.2)",
    Icon: ShieldX,
  },
  UNVERIFIED: {
    label: "Unverified",
    color: "#6b7280",
    bg: "rgba(107,114,128,0.08)",
    border: "rgba(107,114,128,0.12)",
    Icon: HelpCircle,
  },
  unknown: {
    label: "Unknown",
    color: "#6b7280",
    bg: "rgba(107,114,128,0.08)",
    border: "rgba(107,114,128,0.12)",
    Icon: HelpCircle,
  },
}

// ─── Confidence bar ─────────────────────────────────────────────────────────
function ConfidenceBar({ confidence }) {
  const pct = Math.min(100, Math.max(0, confidence || 0))
  const color =
    pct >= 80 ? "#10b981"
    : pct >= 55 ? "#f59e0b"
    : "#ef4444"

  return (
    <div className="flex items-center gap-2 mt-2">
      <div
        className="flex-1 h-1.5 rounded-full overflow-hidden"
        style={{ background: "rgba(255,255,255,0.07)" }}
      >
        <div
          className="h-full rounded-full transition-all duration-700"
          style={{ width: `${pct}%`, background: color }}
        />
      </div>
      <span className="text-[10px] font-semibold tabular-nums shrink-0" style={{ color }}>
        {pct}%
      </span>
    </div>
  )
}

// ─── Copy button ─────────────────────────────────────────────────────────────
function CopyButton({ text }) {
  const [copied, setCopied] = useState(false)
  const handleCopy = async () => {
    await navigator.clipboard.writeText(text)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  return (
    <button
      onClick={handleCopy}
      className="p-0.5 rounded transition-colors hover:bg-white/10"
      title="Copy email"
    >
      {copied
        ? <Check className="w-3 h-3" style={{ color: "#10b981" }} />
        : <Copy className="w-3 h-3" style={{ color: "#6b7280" }} />
      }
    </button>
  )
}

// ─── Main CompanyCard ────────────────────────────────────────────────────────
export default function CompanyCard({ company, onSave, saving, onAddToCampaign }) {
  const [expanded, setExpanded] = useState(false)

  const dm        = company.decision_maker
  const hasDM     = dm && dm.name
  const hasEmail  = !!company.best_email
  const hasEmails = company.emails && company.emails.length > 0
  const statusCfg = EMAIL_STATUS_CONFIG[company.email_status] || EMAIL_STATUS_CONFIG.unknown
  const StatusIcon = statusCfg.Icon

  const favIcon = company.logo_url
    ? company.logo_url
    : `https://www.google.com/s2/favicons?domain=${company.domain}&sz=64`

  const handleCompose = () => {
    // Navigate to compose with pre-filled data
    const params = new URLSearchParams({
      company: company.company_name || company.domain,
      email:   company.best_email || "",
      name:    dm?.name || "",
      title:   dm?.title || "",
    })
    window.location.href = `/compose?${params.toString()}`
  }

  return (
    <div
      className="rounded-xl border transition-all duration-200 overflow-hidden flex flex-col"
      style={{
        background: "#111220",
        borderColor: "rgba(255,255,255,0.07)",
        boxShadow: "0 2px 16px rgba(0,0,0,0.3)",
      }}
    >
      {/* ── Header ──────────────────────────────────────────────────── */}
      <div className="p-5 flex items-start gap-4">
        {/* Logo */}
        <div
          className="w-12 h-12 rounded-lg shrink-0 flex items-center justify-center overflow-hidden border"
          style={{ borderColor: "rgba(255,255,255,0.08)", background: "#1a1b2e" }}
        >
          <img
            src={favIcon}
            alt={company.company_name || company.domain}
            className="w-8 h-8 object-contain"
            onError={(e) => {
              e.target.style.display = "none"
              e.target.nextSibling.style.display = "flex"
            }}
          />
          <Building2 className="w-6 h-6 text-white/30" style={{ display: "none" }} />
        </div>

        {/* Info */}
        <div className="flex-1 min-w-0">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h3
                className="font-semibold text-sm leading-snug truncate"
                style={{ color: "#e8eaf5", fontFamily: "Syne, system-ui, sans-serif" }}
              >
                {company.company_name || company.domain}
              </h3>
              <a
                href={company.website || `https://${company.domain}`}
                target="_blank"
                rel="noopener noreferrer"
                className="flex items-center gap-1 text-xs mt-0.5 hover:opacity-80 transition-opacity"
                style={{ color: "#7c83fd" }}
              >
                <Globe className="w-3 h-3 shrink-0" />
                <span className="truncate">{company.domain}</span>
                <ExternalLink className="w-3 h-3 shrink-0" />
              </a>
            </div>
            {/* Save */}
            <Button
              size="xs"
              variant="outline"
              onClick={() => onSave(company)}
              disabled={saving}
              icon={<Bookmark className="w-3 h-3" />}
              className="shrink-0"
            >
              {saving ? "Saving…" : "Save"}
            </Button>
          </div>

          {/* Meta badges */}
          <div className="flex flex-wrap gap-1.5 mt-2">
            {company.industry && (
              <Badge variant="default" size="xs" className="capitalize">
                {company.industry.split(",")[0].trim()}
              </Badge>
            )}
            {company.employee_count && (
              <span
                className="flex items-center gap-0.5 text-xs px-1.5 py-0.5 rounded"
                style={{ color: "#8b92b0", background: "rgba(255,255,255,0.04)" }}
              >
                <Users className="w-3 h-3" />{company.employee_count}
              </span>
            )}
            {company.headquarters && (
              <span
                className="flex items-center gap-0.5 text-xs px-1.5 py-0.5 rounded truncate max-w-[160px]"
                style={{ color: "#8b92b0", background: "rgba(255,255,255,0.04)" }}
              >
                <MapPin className="w-3 h-3 shrink-0" />{company.headquarters}
              </span>
            )}
          </div>

          {/* Description */}
          {company.description && (
            <p className="text-xs mt-2 line-clamp-2 leading-relaxed" style={{ color: "#6b7280" }}>
              {company.description}
            </p>
          )}

          {/* Confidence bar */}
          <ConfidenceBar confidence={company.email_confidence} />
        </div>
      </div>

      {/* ── Email row ───────────────────────────────────────────────── */}
      <div
        className="px-5 py-3 border-t"
        style={{ borderColor: "rgba(255,255,255,0.05)" }}
      >
        {hasEmail ? (
          <div className="flex items-center gap-2">
            {/* Status pill */}
            <div
              className="flex items-center gap-1 px-2 py-1 rounded-full shrink-0"
              style={{ background: statusCfg.bg, border: `1px solid ${statusCfg.border}` }}
            >
              <StatusIcon className="w-3 h-3" style={{ color: statusCfg.color }} />
              <span className="text-[10px] font-semibold" style={{ color: statusCfg.color }}>
                {statusCfg.label}
              </span>
            </div>
            {/* Email & Source */}
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-1">
                <span
                  className="text-xs font-mono truncate"
                  style={{ color: "#c4c8e8" }}
                  title={company.best_email}
                >
                  {company.best_email}
                </span>
                <CopyButton text={company.best_email} />
              </div>
              {company.email_source && (
                <div className="text-[10px] uppercase font-bold tracking-wider mt-0.5" style={{ color: "#6b7280" }}>
                  Source: {company.email_source}
                </div>
              )}
            </div>
          </div>
        ) : (
          <div className="flex items-center gap-2">
            <HelpCircle className="w-3.5 h-3.5 shrink-0" style={{ color: "#4b5280" }} />
            <span className="text-xs" style={{ color: "#4b5280" }}>No email found</span>
          </div>
        )}
      </div>

      {/* ── Decision Maker ──────────────────────────────────────────── */}
      <div
        className="px-5 py-3 border-t flex items-center gap-3"
        style={{ borderColor: "rgba(255,255,255,0.05)", background: "rgba(255,255,255,0.02)" }}
      >
        {hasDM ? (
          <>
            <div
              className="w-8 h-8 rounded-full flex items-center justify-center text-xs font-semibold shrink-0"
              style={{ background: "linear-gradient(135deg,#7c83fd,#c084fc)", color: "#fff" }}
            >
              {dm.name.charAt(0).toUpperCase()}
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-xs font-semibold truncate" style={{ color: "#e8eaf5" }}>{dm.name}</p>
              {dm.title && <p className="text-xs truncate" style={{ color: "#8b92b0" }}>{dm.title}</p>}
            </div>
            {dm.linkedin && (
              <a
                href={dm.linkedin}
                target="_blank"
                rel="noopener noreferrer"
                className="p-1.5 rounded transition-colors hover:bg-white/10 shrink-0"
                style={{ color: "#0a66c2" }}
                title="LinkedIn profile"
              >
                <Linkedin className="w-4 h-4" />
              </a>
            )}
          </>
        ) : (
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4" style={{ color: "#4b5280" }} />
            <span className="text-xs" style={{ color: "#4b5280" }}>Decision maker not found</span>
          </div>
        )}
      </div>

      {/* ── Action buttons ──────────────────────────────────────────── */}
      {hasEmail && (
        <div
          className="px-5 py-3 border-t flex items-center gap-2"
          style={{ borderColor: "rgba(255,255,255,0.05)" }}
        >
          <button
            onClick={handleCompose}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all hover:opacity-90 active:scale-95"
            style={{
              background: "linear-gradient(135deg,#7c83fd,#c084fc)",
              color: "#fff",
            }}
          >
            <Zap className="w-3 h-3" />
            Generate Email
          </button>
          {onAddToCampaign && (
            <button
              onClick={() => onAddToCampaign(company)}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-all hover:bg-white/5 active:scale-95"
              style={{ borderColor: "rgba(255,255,255,0.1)", color: "#8b92b0" }}
            >
              <PlusCircle className="w-3 h-3" />
              Add to Campaign
            </button>
          )}
        </div>
      )}

      {/* ── Expandable details ──────────────────────────────────────── */}
      {(hasEmails || company.phone || Object.keys(company.social_links || {}).length > 0) && (
        <>
          <button
            onClick={() => setExpanded(!expanded)}
            className="w-full flex items-center justify-between px-5 py-2 text-xs transition-colors hover:bg-white/5 border-t"
            style={{ color: "#8b92b0", borderColor: "rgba(255,255,255,0.04)" }}
          >
            <span>More details</span>
            {expanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          </button>

          {expanded && (
            <div className="px-5 pb-4 space-y-2">
              {hasEmails && (
                <div className="flex flex-wrap gap-2 mt-2">
                  {company.emails.map((email) => (
                    <span
                      key={email}
                      className="flex items-center gap-1 text-xs px-2 py-1 rounded font-mono"
                      style={{ background: "rgba(16,185,129,0.1)", color: "#10b981" }}
                    >
                      <Mail className="w-3 h-3" />{email}
                    </span>
                  ))}
                </div>
              )}
              {company.phone && (
                <div className="flex items-center gap-1.5 text-xs" style={{ color: "#8b92b0" }}>
                  <Phone className="w-3.5 h-3.5" />{company.phone}
                </div>
              )}
              {Object.entries(company.social_links || {}).map(([platform, url]) => (
                <a
                  key={platform}
                  href={url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center gap-1.5 text-xs hover:underline capitalize"
                  style={{ color: "#7c83fd" }}
                >
                  <ExternalLink className="w-3 h-3" />{platform}
                </a>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  )
}
