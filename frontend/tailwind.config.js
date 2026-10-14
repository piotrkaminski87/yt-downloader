/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      fontFamily: {
        serif: ['"Instrument Serif"', 'Georgia', 'serif'],
        sans: ['"Plus Jakarta Sans"', 'Inter', '-apple-system', 'BlinkMacSystemFont', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
      colors: {
        background: '#030712', // Obsidian dark
        surface: '#0B0F19',
        surfaceGlass: 'rgba(255, 255, 255, 0.03)',
        borderGlass: 'rgba(255, 255, 255, 0.08)',
      },
      boxShadow: {
        'glass': '0 8px 32px 0 rgba(0, 0, 0, 0.37)',
        'glass-glow': '0 0 35px -5px rgba(59, 130, 246, 0.25)',
        'neon-blue': '0 0 25px rgba(59, 130, 246, 0.45)',
        'neon-purple': '0 0 25px rgba(168, 85, 247, 0.45)',
        'neon-emerald': '0 0 25px rgba(16, 185, 129, 0.45)',
      },
      animation: {
        'pulse-fast': 'pulse 1.2s cubic-bezier(0.4, 0, 0.6, 1) infinite',
        'glow-pulse': 'glow 3s ease-in-out infinite alternate',
      },
      keyframes: {
        glow: {
          '0%': { opacity: '0.4', filter: 'blur(40px)' },
          '100%': { opacity: '0.8', filter: 'blur(60px)' },
        },
      },
    },
  },
  plugins: [],
};

