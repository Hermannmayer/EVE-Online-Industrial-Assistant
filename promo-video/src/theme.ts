/**
 * 莱茵生命（Rhine Lab）宣传片视觉主题规范 — 与 web/src/styles/rhine.css 1:1 对齐。
 */

export const RHINE_THEME = {
  dark: {
    bg: "#0d1015",
    surface: "#141820",
    border: "#2a3242",
    textPrimary: "#f8fafc",
    textSecondary: "#8b95a7",
    accent: "#ff6b2b",
    gridLine: "rgba(232, 236, 242, 0.045)",
  },
  light: {
    bg: "#f3f0e8",
    surface: "#fcfbf7",
    border: "#d4cec0",
    textPrimary: "#0b0e14",
    textSecondary: "#5f6878",
    accent: "#e85a1c",
    gridLine: "rgba(29, 34, 43, 0.055)",
  },
  fontSans: '"Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif',
  fontMono: '"JetBrains Mono", "Cascadia Mono", Consolas, ui-monospace, monospace',
} as const;

export const VIDEO_SPEC = {
  fps: 60,
  width: 1920,
  height: 1080,
  durationInFrames: 3600,
  scenes: {
    intro: { from: 0, duration: 360 },
    setup: { from: 360, duration: 540 },
    manufacturing: { from: 900, duration: 840 },
    market: { from: 1740, duration: 780 },
    themes: { from: 2520, duration: 600 },
    outro: { from: 3120, duration: 480 },
  },
} as const;
