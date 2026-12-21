/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx,ts,tsx}'],
  theme: {
    extend: {
      colors: {
        graphite: {
          950: '#070A0F',
          900: '#0B0F17',
          850: '#101622',
          800: '#151D2B',
          700: '#1E293B',
          600: '#334155',
        },
        techblue: {
          400: '#38BDF8',
          500: '#2563EB',
          600: '#1D4ED8',
        },
        silver: {
          100: '#F1F5F9',
          200: '#E2E8F0',
          300: '#CBD5E1',
          400: '#94A3B8',
          500: '#64748B',
        },
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
    },
  },
  plugins: [],
};
