/**
 * 莱茵生命（Rhine Lab）主题与导航设计 Token 单一前端源。
 * 数值与 ui_qml/theme/registry.py 与 ui_qml/constants.py 保持 1:1 一致。
 */

export type ThemeId = "rhine-lab-dark" | "rhine-lab-light";
export type AccentId = "orange" | "green" | "blue" | "crimson";
export type BgMode = "horizon" | "grid" | "clean";
export type TransitionMode = "iris" | "glitch" | "none";
export type LogoStyle = "cell" | "plate";

export interface RhineOptions {
  accent: AccentId;
  bg_mode: BgMode;
  transition: TransitionMode;
  logo_style: LogoStyle;
  splash_enabled: boolean;
  toast_enabled: boolean;
}

export const RHINE_DEFAULTS: RhineOptions = {
  accent: "orange",
  bg_mode: "horizon",
  transition: "iris",
  logo_style: "cell",
  splash_enabled: true,
  toast_enabled: true,
};

export interface AccentPreset {
  id: AccentId;
  nameZh: string;
  dark: string;
  light: string;
  textDark: string;
  textLight: string;
}

export const ACCENT_PRESETS: AccentPreset[] = [
  { id: "orange", nameZh: "琥珀橙", dark: "#ff6b2b", light: "#e85a1c", textDark: "#0d1015", textLight: "#ffffff" },
  { id: "green", nameZh: "生命绿", dark: "#2ee59d", light: "#168f5c", textDark: "#0d1015", textLight: "#ffffff" },
  { id: "blue", nameZh: "深海蓝", dark: "#38bdf8", light: "#0284c7", textDark: "#0d1015", textLight: "#ffffff" },
  { id: "crimson", nameZh: "绯红", dark: "#ff4d6d", light: "#d62849", textDark: "#0d1015", textLight: "#ffffff" },
];

export type NavKey = "query" | "estimate" | "industry" | "stationTrading" | "trade" | "watchlist" | "contract" | "storage";

export interface NavItem {
  key: NavKey;
  label: string;
  icon: string;
  accentVar: string;
}

export const NAV_ITEMS: NavItem[] = [
  { key: "query", label: "物品查询", icon: "magnifying-glass", accentVar: "var(--primary)" },
  { key: "estimate", label: "估价", icon: "coins", accentVar: "var(--accent-yellow)" },
  { key: "industry", label: "工业制造", icon: "factory", accentVar: "var(--accent-orange)" },
  { key: "stationTrading", label: "蹲站做市", icon: "coins", accentVar: "var(--accent-cyan)" },
  { key: "trade", label: "跨区跑商", icon: "chart-line", accentVar: "var(--accent-green)" },
  { key: "watchlist", label: "市场监控", icon: "trend-up", accentVar: "var(--accent-red)" },
  { key: "contract", label: "合同市场", icon: "file-text", accentVar: "var(--accent-purple)" },
  { key: "storage", label: "仓库管理", icon: "package", accentVar: "var(--accent-cyan)" },
];

export const TRADE_HUBS = [
  { name: "Jita", label: "吉他 (Jita)", color: "#22d3ee" },
  { name: "Amarr", label: "艾玛 (Amarr)", color: "#f5b82e" },
  { name: "Dodixie", label: "多迪谢 (Dodixie)", color: "#34d399" },
  { name: "Rens", label: "伦斯 (Rens)", color: "#fb923c" },
  { name: "Hek", label: "赫克 (Hek)", color: "#ff4d5a" },
] as const;

export const DURATION_FAST = 150;
export const DURATION_CARD = 200;
export const BG_ELEVATED_DARK = "#202328";
export const PAGE_BG_DARK = "rgba(13, 16, 21, 0.8)";
export const PAGE_BG_LIGHT = "rgba(243, 240, 232, 0.84)";

export const FONT_SCALE_VARS = {
  xs: "var(--fs-xs)",
  sm: "var(--fs-sm)",
  base: "var(--fs-base)",
  md: "var(--fs-md)",
  lg: "var(--fs-lg)",
  xl: "var(--fs-xl)",
} as const;

export function resolveThemeId(raw: string | undefined): ThemeId {
  if (!raw) return "rhine-lab-dark";
  if (raw === "rhine-lab-light" || ["light", "fluent-light", "one-light", "eve-polar", "fluent-bright", "warm-sun"].includes(raw)) {
    return "rhine-lab-light";
  }
  return "rhine-lab-dark";
}
