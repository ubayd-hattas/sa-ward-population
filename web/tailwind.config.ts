import type { Config } from 'tailwindcss'

// Design tokens copied from SA Data Hub (see TOKENS.md for the source commit).
// Fonts are system stacks here: the SA Data Hub web fonts are fetched from Google at build
// time, and this site makes no outside request.
const config: Config = {
  content: ['./src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      fontFamily: {
        sans: ['system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
        display: ['Georgia', 'Cambria', 'Times New Roman', 'serif'],
        mono: ['ui-monospace', 'SFMono-Regular', 'Menlo', 'Consolas', 'monospace'],
      },
      fontSize: {
        caption: ['0.8125rem', { lineHeight: '1.25rem' }],
        small: ['0.9375rem', { lineHeight: '1.5rem' }],
        body: ['1.0625rem', { lineHeight: '1.75rem' }],
        lede: ['1.25rem', { lineHeight: '1.9rem' }],
        h3: ['1.375rem', { lineHeight: '1.8rem' }],
        h2: ['1.75rem', { lineHeight: '2.25rem' }],
        h1: ['2.5rem', { lineHeight: '1.15' }],
        figure: ['4rem', { lineHeight: '1' }],
      },
      colors: {
        paper: 'var(--paper)',
        subtle: 'var(--subtle)',
        ink: 'var(--ink)',
        muted: 'var(--muted)',
        rule: 'var(--rule)',
        accent: 'var(--accent)',
        good: 'var(--good)',
        bad: 'var(--bad)',
        brand: {
          50: '#edfaf4',
          100: '#d3f4e4',
          200: '#aae8cb',
          300: '#72d5ab',
          400: '#39ba85',
          500: '#18a06d',
          600: '#0d8259',
          700: '#0b6848',
          800: '#0c523a',
          900: '#0b4431',
          950: '#04261c',
        },
        gold: {
          300: '#fcd674',
          400: '#f9c231',
          500: '#e8ab10',
          600: '#c98a08',
        },
      },
    },
  },
  plugins: [],
}
export default config
