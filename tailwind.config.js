/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./frontend/src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        cream: "#fffaf0",
        "cream-2": "#fff3d6",
        white: "#ffffff",
        ink: "#1c1917",
        "ink-soft": "#44403c",
        muted: "#78716c",
        yellow: "#fde047",
        "yellow-soft": "#fef9c3",
        "yellow-deep": "#facc15",
        violet: "#7c3aed",
      },
      fontFamily: {
        display: ["Fraunces", "Georgia", "serif"],
        body: ["Public Sans", "ui-sans-serif", "system-ui", "sans-serif"],
        decorative: ["Caveat", "cursive"],
      },
    },
  },
  plugins: [],
}
