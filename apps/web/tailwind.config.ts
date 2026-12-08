import type { Config } from "tailwindcss";

const v = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: ["selector", '[data-theme="dark"]'],
  theme: {
    colors: {
      transparent: "transparent",
      current: "currentColor",
      obsidian: v("obsidian"),
      graphite: v("graphite"),
      panel: v("panel"),
      raised: v("raised"),
      hairline: v("hairline"),
      bone: v("bone"),
      steel: v("steel"),
      dim: v("dim"),
      amber: v("amber"),
      "amber-ink": v("amber-ink"),
      cyan: v("cyan"),
      vermilion: v("vermilion"),
      ochre: v("ochre"),
      moss: v("moss"),
      slate: v("slate"),
      white: "#ffffff",
      black: "#000000",
    },
    fontFamily: {
      display: ['"Barlow Condensed"', "ui-sans-serif", "sans-serif"],
      sans: ['"IBM Plex Sans"', "ui-sans-serif", "system-ui", "sans-serif"],
      mono: ['"IBM Plex Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
    },
    fontSize: {
      // strict modular scale (px / line-height)
      "2xs": ["10px", "14px"],
      xs: ["11px", "16px"],
      sm: ["12px", "18px"],
      base: ["13px", "20px"],
      md: ["14px", "22px"],
      lg: ["16px", "24px"],
      xl: ["20px", "26px"],
      "2xl": ["26px", "30px"],
      "3xl": ["34px", "36px"],
      "4xl": ["44px", "44px"],
      "5xl": ["60px", "58px"],
    },
    borderRadius: { none: "0", xs: "2px", sm: "3px", DEFAULT: "3px", md: "4px", full: "9999px" },
    extend: {
      spacing: { "4.5": "18px", "13": "52px", "15": "60px", "18": "72px", "rail": "56px", "rail-open": "220px" },
      letterSpacing: { micro: "0.14em", label: "0.08em" },
      boxShadow: {
        panel: "inset 0 1px 0 rgb(var(--inner-hi) / 0.05), 0 1px 0 rgb(0 0 0 / 0.25)",
        raised: "inset 0 1px 0 rgb(var(--inner-hi) / 0.07), 0 8px 24px -12px rgb(0 0 0 / 0.6)",
        focus: "0 0 0 2px rgb(var(--obsidian)), 0 0 0 4px rgb(var(--amber))",
      },
      transitionTimingFunction: {
        instrument: "cubic-bezier(0.22, 0.61, 0.36, 1)",
        snap: "cubic-bezier(0.32, 0.72, 0, 1)",
      },
      keyframes: {
        scan: { "0%": { transform: "translateX(-100%)" }, "100%": { transform: "translateX(100%)" } },
        blink: { "0%,100%": { opacity: "1" }, "50%": { opacity: "0.35" } },
      },
      animation: { scan: "scan 1.6s cubic-bezier(0.22,0.61,0.36,1) infinite", blink: "blink 1.4s ease-in-out infinite" },
    },
  },
  plugins: [],
} satisfies Config;
