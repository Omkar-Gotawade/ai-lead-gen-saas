import React, { useState } from 'react'
import { Eye, EyeOff, Lock } from 'lucide-react'

const PasswordInput = React.forwardRef(({
  value,
  onChange,
  placeholder = '••••••••',
  label,
  id,
  required,
  autoComplete = 'current-password',
  className = '',
  inputClassName = '',
  helperText,
  dark = false, // kept for API compatibility — all variants now use dark
}, ref) => {
  const [visible, setVisible] = useState(false)

  return (
    <div className={className}>
      {label && (
        <label htmlFor={id} className="text-xs font-medium mb-1.5 block text-ink-600">
          {label}
        </label>
      )}
      <div className="relative">
        <Lock
          className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 pointer-events-none text-ink-400"
        />
        <input
          ref={ref}
          id={id}
          type={visible ? 'text' : 'password'}
          value={value}
          onChange={onChange}
          required={required}
          autoComplete={autoComplete}
          placeholder={placeholder}
          className={['w-full rounded-lg pl-9 pr-10 py-2 text-sm focus:outline-none focus:ring-2 transition-colors bg-white border border-[var(--border-subtle)] text-ink-900 placeholder:text-ink-300', inputClassName].join(' ')}
          onFocus={e => { e.target.style.borderColor = 'var(--brand-500)'; e.target.style.boxShadow = '0 0 0 3px var(--brand-100)'; }}
          onBlur={e => { e.target.style.borderColor = 'var(--border-subtle)'; e.target.style.boxShadow = 'none'; }}
        />
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          aria-label={visible ? 'Hide password' : 'Show password'}
          className="absolute right-3 top-1/2 -translate-y-1/2 transition-colors focus:outline-none rounded text-ink-400 hover:text-ink-600"
        >
          {visible ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
        </button>
      </div>
      {helperText && (
        <p className="mt-1 text-xs text-ink-500">
          {helperText}
        </p>
      )}
    </div>
  )
})

PasswordInput.displayName = 'PasswordInput'
export default PasswordInput
