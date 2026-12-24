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
          base:     "#0a0b0e",
          surface:  "#12151a",
          elevated: "#1a1e26",
          /** The left side of the chat. */
          chat:     "#0c0e12",
          /** The right side of the chat and other places that show code. */
          panel:    "#0e1015",
          /** The chosen answer mode, and grey bars that stand for code. */
          raised:   "#262c37",
          border:   "#1f242c",
          "border-strong": "#2a2f39",
          /** Border of buttons on a dark background. */
          control:  "#3a414d",
          /** Citations, highlighted code lines, focus rings, and dots of something at work. */
          accent:   "#8cc8ff",
          /** Also the main buttons, with dm-base as their text. */
          "text-1": "#eceef2",
          "text-2": "#a9afba",
          "text-3": "#8f96a1",
          code:     "#c4c9d2",
          "code-keyword": "#d5b3ee",
          "code-string":  "#e6c08a",
        },
      },
      spacing: {
        /** Left and right padding of a page. */
        page: "clamp(18px, 2.5vw, 36px)",
      },
      maxWidth: {
        /** Longer lines of text are hard to read. */
        line: "1100px",
      },
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        // Without ligatures, so that != stays !=.
        mono: [["var(--font-mono)", "monospace"], { fontFeatureSettings: '"liga" 0, "calt" 0' }],
      },
      backgroundImage: {
        "glow-demo":
          "radial-gradient(75% 70% at 100% 0%, rgba(84,140,255,.34), rgba(84,140,255,0) 70%), radial-gradient(60% 60% at 0% 100%, rgba(255,138,110,.22), rgba(255,138,110,0) 70%), radial-gradient(50% 50% at 45% 110%, rgba(214,96,140,.2), rgba(214,96,140,0) 70%)",
        "glow-reading":
          "radial-gradient(50% 50% at 85% 0%, rgba(84,140,255,.17), rgba(84,140,255,0) 70%), radial-gradient(60% 55% at 0% 100%, rgba(255,138,110,.12), rgba(255,138,110,0) 70%), radial-gradient(45% 45% at 60% 110%, rgba(214,96,140,.1), rgba(214,96,140,0) 70%)",
        "glow-main":
          "radial-gradient(70% 46% at 78% 0%, rgba(84,140,255,.16), rgba(84,140,255,0) 70%), radial-gradient(50% 34% at 0% 100%, rgba(255,138,110,.08), rgba(255,138,110,0) 70%)",
        "found-lines": "linear-gradient(90deg, rgba(140,200,255,.2), rgba(140,200,255,.06))",
        /* The soft corner of a repo card: blue, coral, rose. */
        "card-blue":  "radial-gradient(90% 90% at 100% 0%, rgba(84,140,255,.26), rgba(84,140,255,0) 70%)",
        "card-coral": "radial-gradient(90% 90% at 100% 0%, rgba(255,138,110,.26), rgba(255,138,110,0) 70%)",
        "card-rose":  "radial-gradient(90% 90% at 100% 0%, rgba(214,96,140,.26), rgba(214,96,140,0) 70%)",
        "beam": "linear-gradient(180deg, rgba(140,200,255,0), rgba(140,200,255,.16))",
        "sweep": "linear-gradient(90deg, rgba(84,140,255,0), rgba(84,140,255,.2) 50%, rgba(84,140,255,0))",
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
        "find-lines":  "find-lines 8s cubic-bezier(.6,0,.2,1) infinite",
        "say":         "say 8s ease-out infinite",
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
        /* Each code line is 27px high. The bar rests on lines 5-6 and starts on lines 1-2. */
        "find-lines": {
          "0%, 14%":  { transform: "translateY(-108px)" },
          "30%, 46%": { transform: "translateY(-54px)" },
          "64%, 100%": { transform: "translateY(0)" },
        },
        "say": {
          "0%, 66%":   { opacity: "0", transform: "translateY(8px)" },
          "74%, 100%": { opacity: "1", transform: "none" },
        },
        "sweep": {
          from: { transform: "translateX(-100%)" },
          to:   { transform: "translateX(100%)" },
        },
        /* The beam is the lower edge of a layer that is as high as the stage. */
        "beam": {
          "0%":       { transform: "translateY(-100%)", opacity: "1" },
          "90%":      { opacity: "1" },
          "100%":     { transform: "translateY(40px)", opacity: "0" },
        },
        "code-in": {
          "0%":   { transform: "translateY(204px)" },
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
