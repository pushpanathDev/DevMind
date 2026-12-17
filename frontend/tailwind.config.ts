import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        dm: {
          base:     "#09090b",
          surface:  "#111113",
          elevated: "#19191d",
          overlay:  "#222228",
          border:   "#2e2e35",
          "border-hover": "#3f3f48",
          accent:   "#3b82f6",
          "accent-hover": "#2563eb",
          "accent-muted": "#1d4ed8",
          "accent-subtle": "rgba(59,130,246,0.08)",
          "text-1": "#ececef",
          "text-2": "#8b8d98",
          "text-3": "#5c5d6e",
        },
        status: {
          ready:    "#22c55e",
          indexing: "#eab308",
          pending:  "#71717a",
          failed:   "#ef4444",
        },
      },
      fontFamily: {
        sans: ["var(--font-inter)", "Inter", "system-ui", "-apple-system", "sans-serif"],
        mono: ["var(--font-mono)", "JetBrains Mono", "Fira Code", "monospace"],
      },
      backgroundImage: {
        "gradient-radial": "radial-gradient(var(--tw-gradient-stops))",
        "gradient-cta":    "linear-gradient(180deg, #3b82f6 0%, #2563eb 100%)",
      },
      boxShadow: {
        "xs":       "0 1px 2px rgba(0,0,0,0.4)",
        "card":     "0 2px 8px rgba(0,0,0,0.3), 0 0 0 1px rgba(255,255,255,0.03)",
        "card-hover": "0 4px 16px rgba(0,0,0,0.4), 0 0 0 1px rgba(255,255,255,0.06)",
        "modal":    "0 24px 48px rgba(0,0,0,0.5), 0 0 0 1px rgba(255,255,255,0.04)",
        "glow-accent": "0 0 0 1px rgba(59,130,246,0.3), 0 0 20px rgba(59,130,246,0.1)",
        "inner":    "inset 0 1px 0 rgba(255,255,255,0.02)",
      },
      animation: {
        "fade-in":     "fade-in 0.3s ease-out forwards",
        "fade-up":     "fade-up 0.4s ease-out forwards",
        "slide-up":    "slide-up 0.3s ease-out forwards",
        "slide-right": "slide-right 0.3s ease-out forwards",
        "scale-in":    "scale-in 0.2s ease-out forwards",
        "pulse-soft":  "pulse-soft 2.5s ease-in-out infinite",
        "spin-slow":   "spin 8s linear infinite",
      },
      keyframes: {
        "fade-in": {
          from: { opacity: "0" },
          to:   { opacity: "1" },
        },
        "fade-up": {
          from: { opacity: "0", transform: "translateY(8px)" },
          to:   { opacity: "1", transform: "translateY(0)" },
        },
        "slide-up": {
          from: { opacity: "0", transform: "translateY(4px)" },
          to:   { opacity: "1", transform: "translateY(0)" },
        },
        "slide-right": {
          from: { opacity: "0", transform: "translateX(8px)" },
          to:   { opacity: "1", transform: "translateX(0)" },
        },
        "scale-in": {
          from: { opacity: "0", transform: "scale(0.97)" },
          to:   { opacity: "1", transform: "scale(1)" },
        },
        "pulse-soft": {
          "0%, 100%": { opacity: "1" },
          "50%":      { opacity: "0.5" },
        },
      },
      transitionDuration: { "400": "400ms" },
    },
  },
  plugins: [],
};

export default config;
