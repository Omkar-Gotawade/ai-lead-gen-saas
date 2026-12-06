import { Moon, Sun } from 'lucide-react'
import { useTheme } from '../../context/ThemeContext'

export default function ThemeToggle({ className = '' }) {
  const { isDark, toggleTheme } = useTheme()
  const Icon = isDark ? Sun : Moon
  const label = isDark ? 'Switch to light mode' : 'Switch to dark mode'

  return (
    <button type="button" className={`prosario-theme-toggle ${className}`} onClick={toggleTheme} aria-label={label} title={label}>
      <Icon size={17} aria-hidden="true" />
    </button>
  )
}
