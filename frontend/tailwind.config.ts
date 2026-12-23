import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  // On touch screens a tapped row must not keep its hover look.
  future: { hoverOnlyWhenSupported: true },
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
          /** The question of the reader. */
          bubble:   "#1c212a",
          /** Only for citations, highlighted code lines and focus rings. */
          accent:   "#8cc8ff",
          /** Signs that something is ready or at work. */
          teal:     "#2ed6c8",
          blue:     "#548cff",
          /** Also the main buttons, with dm-base as their text. */
          "text-1": "#eceef2",
          "text-2": "#a9aeb5",
          "text-3": "#8a9098",
          code:     "#c9cdd1",
          "code-keyword": "#f2a592",
          "code-string":  "#86d9cf",
        },
      },
      spacing: {
        /** Left and right padding of a page. */
        page: "clamp(18px, 3.4vw, 52px)",
      },
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        // Without ligatures, so that != stays !=.
        mono: [["var(--font-mono)", "monospace"], { fontFeatureSettings: '"liga" 0, "calt" 0' }],
      },
      backgroundImage: {
        "glow-login":
          "radial-gradient(80% 70% at 100% 0%, rgba(84,140,255,.24), rgba(84,140,255,0) 70%), radial-gradient(70% 60% at 20% 100%, rgba(46,214,200,.16), rgba(46,214,200,0) 70%), radial-gradient(45% 40% at 85% 100%, rgba(255,138,110,.09), rgba(255,138,110,0) 70%)",
        "glow-example":
          "radial-gradient(90% 70% at 100% 0%, rgba(84,140,255,.26), rgba(84,140,255,0) 70%), radial-gradient(80% 60% at 60% 100%, rgba(46,214,200,.17), rgba(46,214,200,0) 70%), radial-gradient(45% 40% at 0% 100%, rgba(255,138,110,.09), rgba(255,138,110,0) 70%)",
        "glow-reading":
          "radial-gradient(60% 55% at 100% 100%, rgba(46,214,200,.14), rgba(46,214,200,0) 70%), radial-gradient(50% 50% at 85% 0%, rgba(84,140,255,.17), rgba(84,140,255,0) 70%), radial-gradient(40% 40% at 0% 100%, rgba(255,138,110,.07), rgba(255,138,110,0) 70%)",
        "glow-main":
          "radial-gradient(60% 50% at 100% 0%, rgba(84,140,255,.13), rgba(84,140,255,0) 70%), radial-gradient(55% 45% at 0% 100%, rgba(46,214,200,.09), rgba(46,214,200,0) 70%), radial-gradient(40% 35% at 100% 100%, rgba(255,138,110,.06), rgba(255,138,110,0) 70%)",
        "found-lines": "linear-gradient(90deg, rgba(140,200,255,.2), rgba(46,214,200,.07))",
        "beam": "linear-gradient(180deg, rgba(140,200,255,0), rgba(140,200,255,.16))",
        "sweep": "linear-gradient(90deg, rgba(84,140,255,0), rgba(84,140,255,.2) 45%, rgba(46,214,200,.1) 75%, rgba(46,214,200,0))",
      },
      boxShadow: {
        "modal": "0 24px 48px rgba(0,0,0,0.5)",
      },
      animation: {
        "fade-in":     "fade-in 0.2s ease-out",
        "from-left":   "from-left 0.25s ease-out",
        "from-right":  "from-right 0.25s ease-out",
        "scale-in":    "scale-in 0.2s ease-out",
        "pulse-soft":  "pulse-soft 2.5s ease-in-out infinite",
        "find-lines":  "find-lines 5s cubic-bezier(.6,0,.2,1)",
        "sweep":       "sweep 2.8s ease-in-out infinite",
        /* The pictures of the search. Each one is over within the 1.2 s that a scene stays. */
        "appear":      "fade-in 0.25s ease-out both",
        "beam":        "beam 0.9s linear",
        "beam-loop":   "beam 3.4s ease-in-out infinite",
        "code-in":     "code-in 0.6s ease-out",
        "read-light":  "read-light 0.4s ease-in both",
        "draw":        "draw 0.6s 0.2s ease-in-out both",
      },
      keyframes: {
        "fade-in": {
          from: { opacity: "0" },
          to:   { opacity: "1" },
        },
        "from-left": {
          from: { transform: "translateX(-100%)" },
          to:   { transform: "translateX(0)" },
        },
        "from-right": {
          from: { transform: "translateX(100%)" },
          to:   { transform: "translateX(0)" },
        },
        "scale-in": {
          from: { opacity: "0", transform: "scale(0.97)" },
          to:   { opacity: "1", transform: "scale(1)" },
        },
        "pulse-soft": {
          "0%, 100%": { opacity: "1" },
          "50%":      { opacity: "0.5" },
        },
        /* The code lines on the login page are 27px high. From lines 1-2 over 3-4 to 5-9. */
        "find-lines": {
          "0%, 25%":  { transform: "translateY(-108px)", height: "54px" },
          "42%, 65%": { transform: "translateY(-54px)", height: "54px" },
          "85%":      { transform: "translateY(0)", height: "135px" },
        },
        "sweep": {
          from: { transform: "translateX(-100%)" },
          to:   { transform: "translateX(100%)" },
        },
        /* Over the whole stage, which is 222px high. */
        "beam": {
          "0%":       { transform: "translateY(-40px)", opacity: "1" },
          "90%":      { opacity: "1" },
          "100%":     { transform: "translateY(222px)", opacity: "0" },
        },
        "code-in": {
          "0%":   { transform: "translateY(202px)" },
          "70%":  { transform: "translateY(-14px)" },
          "100%": { transform: "translateY(0)" },
        },
        "read-light": {
          from: { opacity: "1" },
          to:   { opacity: "0" },
        },
        "draw": {
          from: { clipPath: "inset(0 100% 0 0)" },
          to:   { clipPath: "inset(0)" },
        },
      },
    },
  },
  plugins: [],
};

export default config;
