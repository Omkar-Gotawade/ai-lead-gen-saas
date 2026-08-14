import re

with open(r'd:\lead gen\frontend\src\pages\Settings.jsx', 'r', encoding='utf-8') as f:
    content = f.read()

content = re.sub(r'style=\{\{ background: \'rgba\(245,158,11,0.07\)\', border: \'1px solid rgba\(245,158,11,0.18\)\' \}\}', r'className="bg-amber-50 border border-amber-200"', content)
content = re.sub(r'className="flex items-start gap-3 px-4 py-3 rounded-xl text-sm"\s*className="bg-amber-50 border border-amber-200"', r'className="flex items-start gap-3 px-4 py-3 rounded-xl text-sm bg-amber-50 border border-amber-200"', content)

content = re.sub(r'style=\{\{ color: \'#f59e0b\' \}\}', r'className="text-amber-500"', content)
content = re.sub(r'className="h-4 w-4 mt-0.5 shrink-0"\s*className="text-amber-500"', r'className="h-4 w-4 mt-0.5 shrink-0 text-amber-500"', content)

with open(r'd:\lead gen\frontend\src\pages\Settings.jsx', 'w', encoding='utf-8') as f:
    f.write(content)
