import re

with open(r'd:\lead gen\frontend\src\pages\Mailboxes.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

content = content.replace("text-white", "text-ink-900")
content = content.replace("style={{ color: '#4a5168' }}", "className=\"text-ink-500\"")
content = re.sub(r'className="text-sm mt-1"\s*className="text-ink-500"', r'className="text-sm mt-1 text-ink-500"', content)

content = re.sub(r'style=\{\{ background: \'rgba\(255,255,255,0.05\)\', color: \'#6b7290\' \}\}', r'className="bg-brand-50 text-brand-500"', content)
content = re.sub(r'className="w-10 h-10 rounded-full flex items-center justify-center"\s*className="bg-brand-50 text-brand-500"', r'className="w-10 h-10 rounded-full flex items-center justify-center bg-brand-50 text-brand-500"', content)

content = re.sub(r'style=\{\{ color: \'#3d4160\' \}\}', r'className="text-ink-500"', content)
content = re.sub(r'className="text-xs mt-0.5"\s*className="text-ink-500"', r'className="text-xs mt-0.5 text-ink-500"', content)

content = re.sub(r'style=\{\{ borderTop: \'1px solid rgba\(255,255,255,0.05\)\' \}\}', r'style={{ borderTop: \'1px solid var(--border-subtle)\' }}', content)

content = re.sub(r'className="flex items-center gap-1.5"\s*className="text-ink-500"', r'className="flex items-center gap-1.5 text-ink-500"', content)

content = content.replace("text-ink-900/70", "text-ink-700")

content = re.sub(r'style=\{\{ borderTop: \'1px solid rgba\(255,255,255,0.05\)\', background: \'rgba\(255,255,255,0.02\)\' \}\}', r'style={{ borderTop: \'1px solid var(--border-subtle)\', background: \'var(--surface-1)\' }}', content)

content = re.sub(r'style=\{\{\s*background: \'#0f1019\',\s*border: \'1px solid rgba\(255,255,255,0.08\)\',\s*boxShadow: \'0 24px 64px rgba\(0,0,0,0.6\)\',\s*\}\}', r'className="bg-white border border-[var(--border-subtle)] shadow-card-lg"', content)

content = re.sub(r'className="relative w-full max-w-lg mx-4 overflow-hidden rounded-2xl animate-scale-in"\s*className="bg-white border border-\[var\(--border-subtle\)\] shadow-card-lg"', r'className="relative w-full max-w-lg mx-4 overflow-hidden rounded-2xl animate-scale-in bg-white border border-[var(--border-subtle)] shadow-card-lg"', content)

content = re.sub(r'style=\{\{ borderBottom: \'1px solid rgba\(255,255,255,0.07\)\' \}\}', r'style={{ borderBottom: \'1px solid var(--border-subtle)\' }}', content)

content = re.sub(r'className="text-xs mt-0.5"\s*className="text-ink-500"', r'className="text-xs mt-0.5 text-ink-500"', content)

content = content.replace("text-ink-900/30 hover:text-ink-900/70", "text-ink-400 hover:text-ink-900")

content = re.sub(r'className="text-sm mb-4"\s*className="text-ink-500"', r'className="text-sm mb-4 text-ink-600"', content)

# Buttons replacement
content = re.sub(r'style=\{\{ border: \'1px solid rgba\(255,255,255,0.07\)\', background: \'rgba\(255,255,255,0.02\)\' \}\}', r'className="border border-[var(--border-subtle)] bg-[var(--surface-1)]"', content)

content = re.sub(r'onMouseEnter=\{e => \{\s*e.currentTarget.style.borderColor = \'rgba\(245,158,11,0.3\)\'\s*e.currentTarget.style.background = \'rgba\(245,158,11,0.05\)\'\s*\}\}', r'', content)
content = re.sub(r'onMouseLeave=\{e => \{\s*e.currentTarget.style.borderColor = \'rgba\(255,255,255,0.07\)\'\s*e.currentTarget.style.background = \'rgba\(255,255,255,0.02\)\'\s*\}\}', r'', content)

content = re.sub(r'className="w-full flex items-center gap-4 p-4 rounded-xl text-left group transition-all duration-150"\s*className="border border-\[var\(--border-subtle\)\] bg-\[var\(--surface-1\)\]"', r'className="w-full flex items-center gap-4 p-4 rounded-xl text-left group transition-all duration-150 border border-[var(--border-subtle)] bg-[var(--surface-1)] hover:bg-brand-50 hover:border-brand-200"', content)

content = re.sub(r'style=\{\{ background: \'rgba\(255,255,255,0.06\)\', color: \'#6b7290\' \}\}', r'className="bg-white border border-[var(--border-subtle)] text-ink-500 group-hover:text-brand-500"', content)
content = re.sub(r'className="w-10 h-10 rounded-xl flex items-center justify-center transition-colors duration-150"\s*className="bg-white border border-\[var\(--border-subtle\)\] text-ink-500 group-hover:text-brand-500"', r'className="w-10 h-10 rounded-xl flex items-center justify-center transition-colors duration-150 bg-white border border-[var(--border-subtle)] text-ink-500 group-hover:text-brand-500"', content)

content = content.replace("font-medium text-ink-900 text-sm", "font-medium text-ink-900 text-sm group-hover:text-brand-600")

content = re.sub(r'style=\{\{ background: \'rgba\(245,158,11,0.07\)\', border: \'1px solid rgba\(245,158,11,0.18\)\' \}\}', r'className="bg-amber-50 border border-amber-200"', content)
content = re.sub(r'className="p-3 rounded-xl text-xs flex gap-2"\s*className="bg-amber-50 border border-amber-200"', r'className="p-3 rounded-xl text-xs flex gap-2 bg-amber-50 border border-amber-200"', content)

content = re.sub(r'style=\{\{ color: \'#b8891a\' \}\}', r'className="text-amber-800"', content)
content = re.sub(r'<p\s*className="text-amber-800">', r'<p className="text-amber-800">', content)
content = content.replace("text-amber-400", "text-amber-700")

content = re.sub(r'style=\{\{ borderTop: \'1px solid rgba\(255,255,255,0.07\)\' \}\}', r'style={{ borderTop: \'1px solid var(--border-subtle)\' }}', content)

with open(r'd:\lead gen\frontend\src\pages\Mailboxes.jsx', 'w', encoding='utf-8') as f:
    f.write(content)
