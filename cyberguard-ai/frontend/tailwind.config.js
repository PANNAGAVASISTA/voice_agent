/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', '"Fira Code"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        soc: {
          bg: "#0B1120",
          surface: "#111827",
          panel: "#0F172A",
          border: "#1E293B",
          cyan: "#06B6D4",
          emerald: "#10B981",
        },
      },
    },
  },
  plugins: [],
};
