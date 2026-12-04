import type { Config } from "tailwindcss";
export default {
  darkMode: "class",
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: { extend: { colors: { brand: "rgb(var(--brand) / <alpha-value>)", accent: "rgb(var(--accent) / <alpha-value>)" } } },
  plugins: [],
} satisfies Config;
