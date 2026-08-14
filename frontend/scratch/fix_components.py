import re

def fix_card():
    with open(r'd:\lead gen\frontend\src\components\ui\Card.jsx', 'r', encoding='utf-8') as f:
        content = f.read()

    content = re.sub(r'className=\{`rounded-xl shadow-card \$\{className \|\| \'\'\}`\}\s*style=\{\{\s*background: \'#111220\',\s*border: \'1px solid rgba\(255,255,255,0.06\)\',\s*\}\}', r'className={`bg-white border border-[var(--border-subtle)] rounded-xl shadow-card ${className || \'\'}`}', content)
    content = re.sub(r'style=\{\{ fontFamily: \'Syne, system-ui, sans-serif\', color: \'#e8eaf5\' \}\}', r'className="text-ink-900" style={{ fontFamily: \'Syne, system-ui, sans-serif\' }}', content)
    content = re.sub(r'className=\{`text-sm \$\{className \|\| \'\'\}`\}\s*style=\{\{ color: \'#343a52\' \}\}', r'className={`text-sm text-ink-500 ${className || \'\'}`}', content)

    with open(r'd:\lead gen\frontend\src\components\ui\Card.jsx', 'w', encoding='utf-8') as f:
        f.write(content)

def fix_password_input():
    with open(r'd:\lead gen\frontend\src\components\ui\PasswordInput.jsx', 'r', encoding='utf-8') as f:
        content = f.read()
    
    content = re.sub(r'className="text-xs font-medium mb-1.5 block"\s*style=\{\{ color: \'#4a5168\' \}\}', r'className="text-xs font-medium mb-1.5 block text-ink-600"', content)
    content = re.sub(r'className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 pointer-events-none"\s*style=\{\{ color: \'#343a52\' \}\}', r'className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 pointer-events-none text-ink-400"', content)

    # Input style
    content = re.sub(r'className=\{\[\'w-full rounded-lg pl-9 pr-10 py-2 text-sm focus:outline-none focus:ring-2 transition-colors\', inputClassName\]\.join\(\' \'\)\}\s*style=\{\{\s*background: \'#111220\',\s*border: \'1px solid rgba\(255,255,255,0.08\)\',\s*color: \'#c8cce0\',\s*\}\}', r'className={[\'w-full rounded-lg pl-9 pr-10 py-2 text-sm focus:outline-none focus:ring-2 transition-colors bg-white border border-[var(--border-subtle)] text-ink-900 placeholder:text-ink-300\', inputClassName].join(\' \')}', content)
    
    content = content.replace("onFocus={e => { e.target.style.borderColor = '#d97706'; e.target.style.boxShadow = '0 0 0 3px rgba(245,158,11,0.12)'; }}", "onFocus={e => { e.target.style.borderColor = 'var(--brand-500)'; e.target.style.boxShadow = '0 0 0 3px var(--brand-100)'; }}")
    content = content.replace("onBlur={e => { e.target.style.borderColor = 'rgba(255,255,255,0.08)'; e.target.style.boxShadow = 'none'; }}", "onBlur={e => { e.target.style.borderColor = 'var(--border-subtle)'; e.target.style.boxShadow = 'none'; }}")

    content = re.sub(r'className="absolute right-3 top-1/2 -translate-y-1/2 transition-colors focus:outline-none rounded"\s*style=\{\{ color: \'#343a52\' \}\}\s*onMouseEnter=\{e => e\.currentTarget\.style\.color = \'#8b8fa8\'\}\s*onMouseLeave=\{e => e\.currentTarget\.style\.color = \'#343a52\'\}', r'className="absolute right-3 top-1/2 -translate-y-1/2 transition-colors focus:outline-none rounded text-ink-400 hover:text-ink-600"', content)

    content = re.sub(r'className="mt-1 text-xs"\s*style=\{\{ color: \'#343a52\' \}\}', r'className="mt-1 text-xs text-ink-500"', content)
    
    with open(r'd:\lead gen\frontend\src\components\ui\PasswordInput.jsx', 'w', encoding='utf-8') as f:
        f.write(content)

fix_card()
fix_password_input()
