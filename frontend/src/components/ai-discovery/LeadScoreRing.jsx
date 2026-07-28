/**
 * LeadScoreRing — SVG donut ring displaying a lead score (0-100).
 * Color tiers: green ≥ 70, amber 40-69, red < 40.
 */
export default function LeadScoreRing({ score = 0, size = 56 }) {
  const clampedScore = Math.max(0, Math.min(100, score))
  const radius = 22
  const circumference = 2 * Math.PI * radius
  const dash = (clampedScore / 100) * circumference

  const color =
    clampedScore >= 70
      ? { stroke: "#22c55e", text: "#16a34a", bg: "rgba(34,197,94,0.08)" }
      : clampedScore >= 40
      ? { stroke: "#f59e0b", text: "#d97706", bg: "rgba(245,158,11,0.08)" }
      : { stroke: "#ef4444", text: "#dc2626", bg: "rgba(239,68,68,0.08)" }

  return (
    <div
      className="relative flex items-center justify-center rounded-full shrink-0"
      style={{ width: size, height: size, background: color.bg }}
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 52 52"
        className="absolute inset-0 -rotate-90"
      >
        {/* Track */}
        <circle
          cx="26"
          cy="26"
          r={radius}
          fill="none"
          stroke="rgba(255,255,255,0.06)"
          strokeWidth="4"
        />
        {/* Fill */}
        <circle
          cx="26"
          cy="26"
          r={radius}
          fill="none"
          stroke={color.stroke}
          strokeWidth="4"
          strokeLinecap="round"
          strokeDasharray={`${dash} ${circumference}`}
          style={{ transition: "stroke-dasharray 0.6s ease" }}
        />
      </svg>
      <span
        className="relative text-[11px] font-bold leading-none"
        style={{ color: color.text }}
      >
        {clampedScore}
      </span>
    </div>
  )
}
