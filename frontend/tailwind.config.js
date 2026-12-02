/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "BlinkMacSystemFont", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        ivory: "#FAF9F6",
        stone: "#F3F1EC",
        ink: "#18181B",
        muted: "#52525B",
        subtle: "#71717A",
        hairline: "#E5E5E0",
        forest: {
          DEFAULT: "#14452F",
          hover: "#0F3524",
          tint: "#EEF4F0",
        },
      },
    },
  },
  plugins: [],
};
