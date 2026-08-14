import re

with open(r'd:\lead gen\frontend\src\pages\Pricing.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

content = content.replace("style={{ background: '#111220', border: '1px solid rgba(255,255,255,0.06)', borderRadius: 14 }}", "className=\"bg-white border border-[var(--border-subtle)] rounded-2xl\"")
content = re.sub(r'className="cursor-pointer transition-all duration-200"\s*className="bg-white border border-\[var\(--border-subtle\)\] rounded-2xl"', r'className="cursor-pointer transition-all duration-200 bg-white border border-[var(--border-subtle)] rounded-2xl hover:border-brand-500"', content)

content = re.sub(r'onMouseEnter=\{e => e\.currentTarget\.style\.borderColor = \'rgba\(245,158,11,0\.2\)\'\}', '', content)
content = re.sub(r'onMouseLeave=\{e => e\.currentTarget\.style\.borderColor = \'rgba\(255,255,255,0\.06\)\'\}', '', content)

content = re.sub(r'style=\{\{ color: \'#e8eaf5\' \}\}', r'className="text-ink-900"', content)
content = re.sub(r'className="font-semibold text-sm"\s*className="text-ink-900"', r'className="font-semibold text-sm text-ink-900"', content)

content = re.sub(r'style=\{\{ color: \'#343a52\' \}\}', r'className="text-ink-400"', content)
content = re.sub(r'className=\{`shrink-0 w-4 h-4 transition-transform duration-200 \$\{open \? \'rotate-180\' : \'\'\}`\}\s*className="text-ink-400"', r'className={`shrink-0 w-4 h-4 transition-transform duration-200 ${open ? \'rotate-180\' : \'\'} text-ink-400`}', content)

content = re.sub(r'style=\{\{ color: \'#4a5168\' \}\}', r'className="text-ink-500"', content)
content = re.sub(r'className="text-sm leading-relaxed"\s*className="text-ink-500"', r'className="text-sm leading-relaxed text-ink-500"', content)

content = re.sub(r'background: plan.popular \? \'rgba\(245,158,11,0.06\)\' : \'#111220\'', r'background: plan.popular ? \'var(--brand-50)\' : \'var(--surface-0)\'', content)
content = re.sub(r'border: plan.popular \? \'1px solid rgba\(245,158,11,0.35\)\' : \'1px solid rgba\(255,255,255,0.06\)\'', r'border: plan.popular ? \'1px solid var(--brand-300)\' : \'1px solid var(--border-subtle)\'', content)
content = re.sub(r'boxShadow: plan.popular \? \'0 0 40px rgba\(245,158,11,0.1\), inset 0 1px 0 rgba\(245,158,11,0.15\)\' : \'none\'', r'boxShadow: plan.popular ? \'0 8px 24px rgba(245,158,11,0.1)\' : \'var(--shadow-sm)\'', content)

content = re.sub(r'background: \'linear-gradient\(135deg,#d97706,#f59e0b\)\', color: \'#07080f\'', r'background: \'linear-gradient(135deg,#d97706,#f59e0b)\', color: \'white\'', content)
content = re.sub(r'background: \'rgba\(255,255,255,0.06\)\', color: \'#4a5168\', border: \'1px solid rgba\(255,255,255,0.08\)\'', r'background: \'var(--surface-1)\', color: \'var(--ink-600)\', border: \'1px solid var(--border-subtle)\'', content)

content = re.sub(r'style=\{\{ fontFamily: \'Syne, sans-serif\', color: \'#f0f2ff\' \}\}', r'style={{ fontFamily: \'Syne, sans-serif\', color: \'var(--ink-900)\' }}', content)
content = re.sub(r'color: plan.popular \? \'#f59e0b\' : \'#e8eaf5\'', r'color: plan.popular ? \'var(--brand-600)\' : \'var(--ink-900)\'', content)
content = re.sub(r'style=\{\{ color: \'#343a52\' \}\}', r'className="text-ink-500"', content)
content = re.sub(r'className="text-sm ml-1"\s*className="text-ink-500"', r'className="text-sm ml-1 text-ink-500"', content)
content = re.sub(r'className="text-sm"\s*className="text-ink-500"', r'className="text-sm text-ink-500"', content)

content = re.sub(r'color: plan.popular \? \'#f59e0b\' : \'#10b981\'', r'color: plan.popular ? \'var(--brand-500)\' : \'var(--success-500)\'', content)
content = re.sub(r'color: \'#252840\'', r'color: \'var(--ink-300)\'', content)
content = re.sub(r'color: feature.included \? \'#6b7290\' : \'#252840\'', r'color: feature.included ? \'var(--ink-600)\' : \'var(--ink-300)\'', content)

content = re.sub(r'className="text-xs text-center mt-2"\s*style=\{\{ color: \'var\(--ink-300\)\' \}\}', r'className="text-xs text-center mt-2 text-ink-400"', content)

content = re.sub(r'background: \'linear-gradient\(135deg, rgba\(245,158,11,0.08\) 0%, rgba\(6,182,212,0.04\) 100%\)\'', r'background: \'linear-gradient(135deg, var(--brand-50) 0%, var(--surface-1) 100%)\'', content)
content = re.sub(r'border: \'1px solid rgba\(245,158,11,0.2\)\'', r'border: \'1px solid var(--brand-200)\'', content)
content = re.sub(r'boxShadow: \'0 0 40px rgba\(245,158,11,0.05\)\'', r'boxShadow: \'none\'', content)

content = re.sub(r'className="text-sm"\s*className="text-ink-500"', r'className="text-sm text-ink-500"', content)

with open(r'd:\lead gen\frontend\src\pages\Pricing.jsx', 'w', encoding='utf-8') as f:
    f.write(content)
