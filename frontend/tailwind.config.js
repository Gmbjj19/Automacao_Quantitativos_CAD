/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx,ts,tsx}'],
  theme: {
    extend: {
      colors: {
        graphite: {
          950: '#06080D',
          900: '#0B0F18',
          850: '#101624',
          800: '#161F30',
          750: '#1B263B',
          700: '#243148',
          600: '#364663',
        },
        techblue: {
          300: '#7DD3FC',
          400: '#38BDF8',
          500: '#2563EB',
          600: '#1D4ED8',
          700: '#1E40AF',
        },
        silver: {
          50: '#F8FAFC',
          100: '#F1F5F9',
          200: '#E2E8F0',
          300: '#CBD5E1',
          400: '#94A3B8',
          500: '#64748B',
        },
      },
      fontFamily: {
        display: ['Plus Jakarta Sans', 'Inter', 'system-ui', 'sans-serif'],
        sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      boxShadow: {
        surface: '0 1px 0 0 rgba(255,255,255,0.04) inset, 0 12px 32px -12px rgba(0,0,0,0.65)',
        glow: '0 0 0 1px rgba(56,189,248,0.28), 0 8px 28px -8px rgba(37,99,235,0.45)',
        card: '0 1px 0 0 rgba(255,255,255,0.05) inset, 0 8px 24px -10px rgba(0,0,0,0.55)',
      },
    },
  },
  plugins: [],
};
