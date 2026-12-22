/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        navy: {
          950: '#070D1B',
          900: '#0B1326',
          850: '#0F1A33',
          800: '#152242',
          700: '#1E3058',
          600: '#2A4173',
        },
        brand: {
          blue: '#3B82F6',
          indigo: '#6366F1',
          violet: '#7C3AED',
          cyan: '#06B6D4',
        },
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
        display: ['Plus Jakarta Sans', 'Inter', 'system-ui', 'sans-serif'],
      },
      boxShadow: {
        'soft': '0 4px 24px -6px rgba(11, 19, 38, 0.08)',
        'card': '0 2px 12px -2px rgba(11, 19, 38, 0.06), 0 0 0 1px rgba(15, 23, 42, 0.04)',
        'glow': '0 0 28px -6px rgba(99, 102, 241, 0.35)',
      },
    },
  },
  plugins: [],
}
