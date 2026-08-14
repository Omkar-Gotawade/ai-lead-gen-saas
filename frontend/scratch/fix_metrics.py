import re

with open(r'd:\lead gen\frontend\src\pages\MetricsDashboard.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

content = content.replace("className=\"bg-surface border border-ink-100 rounded-xl p-5\"", "className=\"bg-white border border-[var(--border-subtle)] rounded-xl p-5\"")

content = content.replace("style={{ background: '#111220', border: '1px solid rgba(255,255,255,0.06)' }}", "className=\"bg-white border border-[var(--border-subtle)]\"")
content = re.sub(r'className="flex flex-wrap items-end gap-3 rounded-xl px-4 py-3"\s*className="bg-white border border-\[var\(--border-subtle\)\]"', r'className="flex flex-wrap items-end gap-3 rounded-xl px-4 py-3 bg-white border border-[var(--border-subtle)]"', content)

content = re.sub(r'style=\{\{ color: \'#343a52\' \}\}', r'className="text-ink-500"', content)
content = re.sub(r'className="text-\[11px\] font-medium uppercase tracking-wide"\s*className="text-ink-500"', r'className="text-[11px] font-medium uppercase tracking-wide text-ink-500"', content)

content = re.sub(r'style=\{\{ background: \'#0d0e18\', border: \'1px solid rgba\(255,255,255,0.07\)\', color: \'#c8cce0\' \}\}', r'className="bg-ink-50 border border-[var(--border-subtle)] text-ink-900"', content)
content = re.sub(r'className="text-sm rounded-lg px-3 py-1.5 focus:outline-none transition-colors"\s*className="bg-ink-50 border border-\[var\(--border-subtle\)\] text-ink-900"', r'className="text-sm rounded-lg px-3 py-1.5 focus:outline-none transition-colors bg-ink-50 border border-[var(--border-subtle)] text-ink-900"', content)

content = content.replace("onFocus={e => e.target.style.borderColor = '#d97706'}", "onFocus={e => e.target.style.borderColor = 'var(--brand-500)'}")
content = content.replace("onBlur={e => e.target.style.borderColor = 'rgba(255,255,255,0.07)'}", "onBlur={e => e.target.style.borderColor = 'var(--border-subtle)'}")

content = content.replace("text-white", "text-ink-900")
content = content.replace("hover:bg-white/[0.02]", "hover:bg-brand-50")
content = content.replace("style={{ color: '#f0f2ff' }}", "className=\"text-ink-900\"")
content = re.sub(r'className="text-3xl stat-number"\s*className="text-ink-900"', r'className="text-3xl stat-number text-ink-900"', content)
content = re.sub(r'className="text-xs font-semibold uppercase tracking-widest"\s*className="text-ink-500"', r'className="text-xs font-semibold uppercase tracking-widest text-ink-500"', content)

with open(r'd:\lead gen\frontend\src\pages\MetricsDashboard.jsx', 'w', encoding='utf-8') as f:
    f.write(content)
