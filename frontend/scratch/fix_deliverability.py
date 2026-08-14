import re

with open(r'd:\lead gen\frontend\src\pages\Deliverability.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

# Make replacements
content = content.replace("style={{ background: '#111220', border: '1px solid rgba(255,255,255,0.06)' }}", "className=\"flex flex-col md:flex-row justify-between items-start md:items-center gap-4 p-5 rounded-xl bg-white border border-[var(--border-subtle)]\"")
content = content.replace("className=\"flex flex-col md:flex-row justify-between items-start md:items-center gap-4 p-5 rounded-xl\"\n        className=\"flex flex-col md:flex-row justify-between items-start md:items-center gap-4 p-5 rounded-xl bg-white border border-[var(--border-subtle)]\"", "className=\"flex flex-col md:flex-row justify-between items-start md:items-center gap-4 p-5 rounded-xl bg-white border border-[var(--border-subtle)]\"")
content = re.sub(r'className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4 p-5 rounded-xl"\n\s*style=\{\{ background: \'#111220\', border: \'1px solid rgba\(255,255,255,0.06\)\' \}\}', r'className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4 p-5 rounded-xl bg-white border border-[var(--border-subtle)]"', content)

content = content.replace("text-white", "text-ink-900")
content = content.replace("style={{ color: '#4a5168' }}", "className=\"text-ink-600\"")
content = content.replace("className=\"text-sm flex items-center gap-2 mt-0.5\" className=\"text-ink-600\"", "className=\"text-sm flex items-center gap-2 mt-0.5 text-ink-600\"")

content = re.sub(r'className="text-sm flex items-center gap-2 mt-0.5"\s*style=\{\{ color: \'#4a5168\' \}\}', r'className="text-sm flex items-center gap-2 mt-0.5 text-ink-600"', content)
content = re.sub(r'style=\{\{ color: \'#252840\' \}\}', r'className="text-ink-300"', content)

content = content.replace("style={{ color: '#3d4160' }}", "className=\"text-ink-500\"")
content = re.sub(r'<CardDescription\s*style=\{\{ color: \'#3d4160\' \}\}>', r'<CardDescription className="text-ink-500">', content)
content = re.sub(r'<span\s*className="text-xs mt-0.5"\s*style=\{\{ color: \'#3d4160\' \}\}>', r'<span className="text-xs mt-0.5 text-ink-500">', content)

content = re.sub(r'className="w-full mt-2 p-4 rounded-xl space-y-2"\s*style=\{\{ background: \'rgba\(255,255,255,0.03\)\', border: \'1px solid rgba\(255,255,255,0.05\)\' \}\}', r'className="w-full mt-2 p-4 rounded-xl space-y-2 bg-brand-50 border border-brand-100"', content)

content = re.sub(r'<span\s*style=\{\{ color: \'#6b7290\' \}\}\s*className="font-medium">', r'<span className="text-ink-600 font-medium">', content)

content = re.sub(r'className="w-full rounded-full h-1.5"\s*style=\{\{ background: \'rgba\(255,255,255,0.07\)\' \}\}', r'className="w-full rounded-full h-1.5 bg-ink-100"', content)
content = re.sub(r'<p\s*className="text-xs text-center pt-0.5"\s*style=\{\{ color: \'#3d4160\' \}\}>', r'<p className="text-xs text-center pt-0.5 text-ink-500">', content)

content = re.sub(r'style=\{\{ borderBottom: idx < arr.length - 1 \? \'1px solid rgba\(255,255,255,0.05\)\' : \'none\' \}\}', r'style={{ borderBottom: idx < arr.length - 1 ? \'1px solid var(--border-subtle)\' : \'none\' }}', content)
content = content.replace("rgba(255,255,255,0.02)", "rgba(0,0,0,0.02)")

content = re.sub(r'<p\s*className="text-xs mt-0.5"\s*style=\{\{ color: \'#3d4160\' \}\}>', r'<p className="text-xs mt-0.5 text-ink-500">', content)

content = re.sub(r'className="text-xs p-2 rounded-lg max-w-\[200px\] overflow-auto font-mono"\s*style=\{\{ background: \'rgba\(255,255,255,0.04\)\', color: \'#6b7290\', border: \'1px solid rgba\(255,255,255,0.06\)\' \}\}', r'className="text-xs p-2 rounded-lg max-w-[200px] overflow-auto font-mono bg-ink-50 text-ink-600 border border-[var(--border-subtle)]"', content)

content = re.sub(r'<p\s*className="text-sm"\s*style=\{\{ color: \'#4a5168\' \}\}>', r'<p className="text-sm text-ink-600">', content)
content = re.sub(r'style=\{\{ background: \'rgba\(239,68,68,0.07\)\', border: \'1px solid rgba\(239,68,68,0.15\)\' \}\}', r'className="bg-red-50 border border-red-100"', content)

content = content.replace("className=\"mb-5 p-4 rounded-xl space-y-2\"\n                  className=\"bg-red-50 border border-red-100\"", "className=\"mb-5 p-4 rounded-xl space-y-2 bg-red-50 border border-red-100\"")
content = re.sub(r'className="mb-5 p-4 rounded-xl space-y-2"\s*className="bg-red-50 border border-red-100"', r'className="mb-5 p-4 rounded-xl space-y-2 bg-red-50 border border-red-100"', content)

content = re.sub(r'style=\{\{ color: \'#f87171\' \}\}', r'className="text-red-700"', content)
content = re.sub(r'style=\{\{ color: \'#6b7290\' \}\}', r'className="text-ink-600"', content)

with open(r'd:\lead gen\frontend\src\pages\Deliverability.jsx', 'w', encoding='utf-8') as f:
    f.write(content)
