/** @type {import('tailwindcss').Config} */
export default {
  content: ["./*.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        mystery: {
          900: "rgb(var(--c-900) / <alpha-value>)",
          800: "rgb(var(--c-800) / <alpha-value>)",
          700: "rgb(var(--c-700) / <alpha-value>)",
          600: "rgb(var(--c-600) / <alpha-value>)",
          500: "rgb(var(--c-500) / <alpha-value>)",
          400: "rgb(var(--c-400) / <alpha-value>)",
          300: "rgb(var(--c-300) / <alpha-value>)",
          200: "rgb(var(--c-200) / <alpha-value>)",
          100: "rgb(var(--c-100) / <alpha-value>)",
        },
      },
      keyframes: {
        "fade-in": {
          "0%": { opacity: "0" },
          "100%": { opacity: "1" },
        },
      },
      animation: {
        "fade-in": "fade-in 1s ease-out forwards",
      },
    },
  },
  plugins: [],
};
