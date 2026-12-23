import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        dm: {
          base:     "#0a0b0d",
          surface:  "#111316",
          elevated: "#15181c",
          /** Side panels that show code. */
          panel:    "#0d0f11",
          border:   "#1d2126",
          "border-strong": "#2a2f36",
          /** Border of buttons on a dark background. */
          control:  "#3a4149",
          /** Means "found" or "main action". Text on it is dm-base. */
          accent:   "#c8ff2e",
          "accent-subtle": "#1c220d",
          "accent-2": "#2ee6d6",
          "text-1": "#eceeef",
          "text-2": "#a9aeb5",
          "text-3": "#8a9098",
          code:     "#c9cdd1",
        },
      },
      spacing: {
        /** Left and right padding of a page. */
        page: "clamp(18px, 3.4vw, 52px)",
      },
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "monospace"],
      },
      backgroundImage: {
        "glow-login":
          "radial-gradient(80% 70% at 100% 0%, rgba(200,255,46,.22), rgba(200,255,46,0) 70%), radial-gradient(70% 60% at 20% 100%, rgba(46,230,214,.18), rgba(46,230,214,0) 70%)",
        "glow-example":
          "radial-gradient(90% 70% at 100% 0%, rgba(200,255,46,.24), rgba(200,255,46,0) 70%), radial-gradient(80% 60% at 60% 100%, rgba(46,230,214,.2), rgba(46,230,214,0) 70%)",
        "glow-reading":
          "radial-gradient(60% 55% at 100% 100%, rgba(46,230,214,.16), rgba(46,230,214,0) 70%), radial-gradient(50% 50% at 85% 0%, rgba(200,255,46,.14), rgba(200,255,46,0) 70%)",
        "found-lines": "linear-gradient(90deg, rgba(200,255,46,.2), rgba(46,230,214,.07))",
        "sweep": "linear-gradient(90deg, rgba(200,255,46,0), rgba(200,255,46,.2) 45%, rgba(46,230,214,.1) 75%, rgba(46,230,214,0))",
      },
      boxShadow: {
        "modal": "0 24px 48px rgba(0,0,0,0.5)",
      },
      animation: {
        "fade-in":     "fade-in 0.2s ease-out",
        "fade-up":     "fade-up 0.3s ease-out",
        "slide-right": "slide-right 0.3s ease-out",
        "scale-in":    "scale-in 0.2s ease-out",
        "pulse-soft":  "pulse-soft 2.5s ease-in-out infinite",
        "find-lines":  "find-lines 7s cubic-bezier(.6,0,.2,1) infinite alternate",
        "sweep":       "sweep 2.8s ease-in-out infinite",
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
        /* The code lines on the login page are 27px high: 0, 4 and 8 lines down. */
        "find-lines": {
          "0%, 30%":   { transform: "translateY(0)" },
          "45%, 70%":  { transform: "translateY(108px)" },
          "85%, 100%": { transform: "translateY(216px)" },
        },
        "sweep": {
          from: { transform: "translateX(-100%)" },
          to:   { transform: "translateX(100%)" },
        },
      },
    },
  },
  plugins: [],
};

export default config;
