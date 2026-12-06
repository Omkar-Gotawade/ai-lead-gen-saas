/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // Sidebar & shell
        sidebar: {
          bg:      '#ffffff',
          border:  '#e2e8f0',
          hover:   '#f1f5f9',
          active:  '#e2e8f0',
          text:    '#475569',
          muted:   '#94a3b8',
        },
        // Surface / canvas
        canvas:  'var(--surface-1)',
        surface: {
          DEFAULT: 'var(--surface-0)',
          0: 'var(--surface-0)',
          1: 'var(--surface-1)',
          2: 'var(--surface-2)',
          3: 'var(--surface-3)',
        },
        // Brand accent — slate blue
        brand: {
          50:  '#eff6fc',
          100: '#e1effa',
          200: '#c7def0',
          300: '#aed0eb',
          400: '#5d94be',
          500: '#294f76',
          600: '#234666',
          700: '#183956',
          800: '#132d47',
          900: '#0d2235',
        },
        // Secondary accent - vibrant cyan/purple
        accent: {
          300: '#5bf4ff',
          400: '#00d4ff',
          500: '#00b8ff',
          600: '#0090ff',
        },
        // Adaptive neutral text/ink scale
        ink: {
          50:  'var(--ink-50)',
          100: 'var(--ink-100)',
          200: 'var(--ink-200)',
          300: 'var(--ink-300)',
          400: 'var(--ink-400)',
          500: 'var(--ink-500)',
          600: 'var(--ink-600)',
          700: 'var(--ink-700)',
          800: 'var(--ink-800)',
          900: 'var(--ink-900)',
        },
        // Status colors
        success: { light: '#d1fae5', DEFAULT: '#10b981', dark: '#065f46' },
        warning: { light: '#fef3c7', DEFAULT: '#f59e0b', dark: '#92400e' },
        danger:  { light: '#fee2e2', DEFAULT: '#ef4444', dark: '#991b1b' },
        info:    { light: '#dbeafe', DEFAULT: '#3b82f6', dark: '#1e40af' },
        // Border colors
        border: {
          DEFAULT: 'var(--border-subtle)',
          subtle:  'var(--border-subtle)',
          muted:   'var(--border-muted)',
          strong:  'var(--border-active)'
        },
      },
      fontFamily: {
        sans:    ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
        display: ['Outfit', 'Inter', 'system-ui', '-apple-system', 'sans-serif'],
        mono:    ['JetBrains Mono', 'Fira Code', 'monospace'],
      },
      fontSize: {
        '2xs': ['0.625rem', { lineHeight: '0.875rem' }],
      },
      borderRadius: {
        '4xl': '2rem',
      },
      boxShadow: {
        'soft':       '0 2px 5px -1px rgba(50, 50, 93, 0.25), 0 1px 3px -1px rgba(0, 0, 0, 0.3)',
        'card':       '0 2px 5px -1px rgba(50, 50, 93, 0.25), 0 1px 3px -1px rgba(0, 0, 0, 0.3)',
        'card-md':    '0 13px 27px -5px rgba(50, 50, 93, 0.25), 0 8px 16px -8px rgba(0, 0, 0, 0.3)',
        'card-lg':    '0 30px 60px -12px rgba(50, 50, 93, 0.25), 0 18px 36px -18px rgba(0, 0, 0, 0.3)',
        'inner-sm':   'inset 0 1px 2px 0 rgba(0,0,0,0.05)',
        'sidebar':    '4px 0 24px 0 rgba(0,0,0,0.05)',
      },
      backgroundImage: {
        'gradient-brand':   'linear-gradient(135deg, #8c98ff 0%, #635bff 100%)',
        'gradient-brand-v': 'linear-gradient(180deg, #8c98ff 0%, #635bff 100%)',
        'gradient-surface': 'linear-gradient(180deg, #f6f9fc 0%, #ffffff 100%)',
        'gradient-dark':    'linear-gradient(135deg, #0a2540 0%, #1e293b 100%)',
        'stripe-mesh':      'radial-gradient(at 0% 0%, hsla(253,16%,7%,1) 0, transparent 50%), radial-gradient(at 50% 0%, hsla(225,39%,30%,1) 0, transparent 50%), radial-gradient(at 100% 0%, hsla(339,49%,30%,1) 0, transparent 50%)',
        'noise':            "url(\"data:image/svg+xml,%3Csvg viewBox='0 0 256 256' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='noise'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='4' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23noise)' opacity='0.04'/%3E%3C/svg%3E\")",
      },
      keyframes: {
        'fade-in':      { from: { opacity: '0' }, to: { opacity: '1' } },
        'fade-up':      { from: { opacity: '0', transform: 'translateY(20px)' }, to: { opacity: '1', transform: 'translateY(0)' } },
        'fade-down':    { from: { opacity: '0', transform: 'translateY(-20px)' }, to: { opacity: '1', transform: 'translateY(0)' } },
        'slide-right':  { from: { opacity: '0', transform: 'translateX(-20px)' }, to: { opacity: '1', transform: 'translateX(0)' } },
        'slide-left':   { from: { opacity: '0', transform: 'translateX(20px)' }, to: { opacity: '1', transform: 'translateX(0)' } },
        'scale-in':     { from: { opacity: '0', transform: 'scale(0.9)' }, to: { opacity: '1', transform: 'scale(1)' } },
        'shimmer':      { from: { backgroundPosition: '-200% 0' }, to: { backgroundPosition: '200% 0' } },
        'spin-slow':    { to: { transform: 'rotate(360deg)' } },
        'pulse-soft':   { '0%, 100%': { opacity: '1' }, '50%': { opacity: '0.6' } },
        'bounce-sm':    { '0%, 100%': { transform: 'translateY(0)' }, '50%': { transform: 'translateY(-4px)' } },
        'sidebar-in':   { from: { transform: 'translateX(-100%)' }, to: { transform: 'translateX(0)' } },
        'glow-pulse':   { '0%, 100%': { boxShadow: '0 4px 20px rgba(59,130,246,0.2)' }, '50%': { boxShadow: '0 4px 30px rgba(59,130,246,0.45)' } },
        'brand-sweep':  { from: { backgroundPosition: '200% center' }, to: { backgroundPosition: '-200% center' } },
      },
      animation: {
        'fade-in':     'fade-in 0.4s ease-out',
        'fade-up':     'fade-up 0.5s ease-out',
        'fade-down':   'fade-down 0.5s ease-out',
        'slide-right': 'slide-right 0.5s ease-out',
        'slide-left':  'slide-left 0.5s ease-out',
        'scale-in':    'scale-in 0.4s cubic-bezier(0.175, 0.885, 0.32, 1.275)',
        'shimmer':     'shimmer 2.5s linear infinite',
        'spin-slow':   'spin-slow 4s linear infinite',
        'pulse-soft':  'pulse-soft 3s ease-in-out infinite',
        'bounce-sm':   'bounce-sm 2s ease-in-out infinite',
        'sidebar-in':  'sidebar-in 0.3s ease-out',
        'glow-pulse':  'glow-pulse 3s ease-in-out infinite',
        'brand-sweep': 'brand-sweep 3s linear infinite',
      },
      transitionTimingFunction: {
        'spring': 'cubic-bezier(0.175, 0.885, 0.32, 1.275)',
        'smooth': 'cubic-bezier(0.4, 0, 0.2, 1)',
      },
    },
  },
  plugins: [],
}

