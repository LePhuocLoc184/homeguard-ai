/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{js,jsx,ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Be Vietnam Pro"', 'system-ui', '-apple-system', 'BlinkMacSystemFont', 'sans-serif'],
      },
      colors: {
        canvas: 'var(--bg-canvas)',
        surface: 'var(--bg-surface)',
        subtle: 'var(--bg-subtle)',
        elevated: 'var(--bg-elevated)',
        hoverbg: 'var(--bg-surface-hover)',
        line: 'var(--border-subtle)',
        strong: 'var(--border-strong)',
        ink: 'var(--text-primary)',
        secondary: 'var(--text-secondary)',
        muted: 'var(--text-muted)',
        caption: 'var(--text-caption)',
        accent: {
          DEFAULT: 'var(--accent)',
          hover: 'var(--accent-hover)',
          fg: 'var(--accent-fg)',
          text: 'var(--accent-text)',
          soft: 'var(--accent-soft)',
          border: 'var(--accent-border)',
        },
        status: {
          safe: 'var(--status-safe)',
          'safe-soft': 'var(--status-safe-soft)',
          warn: 'var(--status-warn)',
          'warn-soft': 'var(--status-warn-soft)',
          danger: 'var(--status-danger)',
          'danger-soft': 'var(--status-danger-soft)',
          info: 'var(--status-info)',
          'info-soft': 'var(--status-info-soft)',
        },
      },
      boxShadow: {
        'surface-sm': 'var(--shadow-sm)',
        'surface-md': 'var(--shadow-md)',
        elevated: 'var(--shadow-lg)',
        rim: 'var(--shadow-rim)',
      },
      transitionTimingFunction: {
        'out-expo': 'var(--ease-out-expo)',
        spring: 'var(--ease-spring)',
      },
    },
  },
  plugins: [],
};
