/**
 * IcpCard — Displays the AI-generated Ideal Customer Profile.
 */
import { Target, Briefcase, Users, Lightbulb, AlertTriangle } from "lucide-react"

export default function IcpCard({ icp }) {
  if (!icp) return null

  const {
    target_industries = [],
    target_titles = [],
    target_company_sizes = [],
    value_proposition = "",
    pain_points = [],
  } = icp

  return (
    <div
      className="rounded-xl p-4 space-y-4"
      style={{
        background: "linear-gradient(135deg, rgba(245,158,11,0.06), rgba(16,185,129,0.04))",
        border: "1px solid rgba(245,158,11,0.15)",
      }}
    >
      <div className="flex items-center gap-2">
        <div
          className="w-7 h-7 rounded-lg flex items-center justify-center"
          style={{ background: "rgba(245,158,11,0.15)" }}
        >
          <Target className="w-4 h-4 text-amber-400" />
        </div>
        <h3 className="text-sm font-semibold text-white" style={{ fontFamily: "Syne, sans-serif" }}>
          Ideal Customer Profile
        </h3>
      </div>

      {value_proposition && (
        <p className="text-xs text-white/70 leading-relaxed italic border-l-2 pl-3" style={{ borderColor: "#f59e0b" }}>
          "{value_proposition}"
        </p>
      )}

      <div className="grid grid-cols-1 gap-3">
        {target_industries.length > 0 && (
          <IcpSection icon={<Briefcase className="w-3.5 h-3.5" />} label="Industries">
            {target_industries.map((ind) => (
              <Chip key={ind} color="amber">{ind}</Chip>
            ))}
          </IcpSection>
        )}

        {target_titles.length > 0 && (
          <IcpSection icon={<Users className="w-3.5 h-3.5" />} label="Decision-Maker Titles">
            {target_titles.map((t) => (
              <Chip key={t} color="blue">{t}</Chip>
            ))}
          </IcpSection>
        )}

        {target_company_sizes.length > 0 && (
          <IcpSection icon={<Lightbulb className="w-3.5 h-3.5" />} label="Company Size">
            {target_company_sizes.map((s) => (
              <Chip key={s} color="purple">{s}</Chip>
            ))}
          </IcpSection>
        )}

        {pain_points.length > 0 && (
          <IcpSection icon={<AlertTriangle className="w-3.5 h-3.5" />} label="Pain Points">
            <ul className="space-y-1 mt-1">
              {pain_points.map((pp, i) => (
                <li key={i} className="flex items-start gap-1.5 text-xs text-white/60">
                  <span className="mt-0.5 w-1 h-1 rounded-full bg-amber-400 shrink-0" />
                  {pp}
                </li>
              ))}
            </ul>
          </IcpSection>
        )}
      </div>
    </div>
  )
}

function IcpSection({ icon, label, children }) {
  return (
    <div>
      <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-white/40 mb-1.5">
        <span className="text-amber-400/70">{icon}</span>
        {label}
      </div>
      <div className="flex flex-wrap gap-1.5">{children}</div>
    </div>
  )
}

function Chip({ children, color = "amber" }) {
  const colors = {
    amber:  { bg: "rgba(245,158,11,0.1)",  text: "#fbbf24", border: "rgba(245,158,11,0.2)" },
    blue:   { bg: "rgba(99,102,241,0.1)",  text: "#818cf8", border: "rgba(99,102,241,0.2)" },
    purple: { bg: "rgba(168,85,247,0.1)",  text: "#c084fc", border: "rgba(168,85,247,0.2)" },
  }
  const c = colors[color] || colors.amber
  return (
    <span
      className="px-2 py-0.5 rounded-full text-[11px] font-medium"
      style={{ background: c.bg, color: c.text, border: `1px solid ${c.border}` }}
    >
      {children}
    </span>
  )
}
