/**
 * 莱茵生命（Rhine Lab）主题与导航设计 Token 单一前端源。
 * 数值与 ui_qml/theme/registry.py 与 ui_qml/constants.py 保持 1:1 一致。
 */

import i18n from "../i18n";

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
  splash_enabled: false,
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
  { id: "orange", get nameZh() { return i18n.t("common.theme.accents.orange"); }, dark: "#ff6b2b", light: "#e85a1c", textDark: "#0d1015", textLight: "#ffffff" },
  { id: "green", get nameZh() { return i18n.t("common.theme.accents.green"); }, dark: "#2ee59d", light: "#168f5c", textDark: "#0d1015", textLight: "#ffffff" },
  { id: "blue", get nameZh() { return i18n.t("common.theme.accents.blue"); }, dark: "#38bdf8", light: "#0284c7", textDark: "#0d1015", textLight: "#ffffff" },
  { id: "crimson", get nameZh() { return i18n.t("common.theme.accents.crimson"); }, dark: "#ff4d6d", light: "#d62849", textDark: "#0d1015", textLight: "#ffffff" },
];

export type NavKey = "dashboard" | "query" | "estimate" | "industry" | "trade" | "watchlist" | "contract" | "storage";

export interface NavItem {
  key: NavKey;
  label: string;
  icon: string;
  accentVar: string;
}

export const NAV_ITEMS: NavItem[] = [
  { key: "dashboard", get label() { return i18n.t("common.theme.nav.dashboard"); }, icon: "chart-bar", accentVar: "var(--primary)" },
  { key: "query", get label() { return i18n.t("common.theme.nav.query"); }, icon: "magnifying-glass", accentVar: "var(--accent-cyan)" },
  { key: "estimate", get label() { return i18n.t("common.theme.nav.estimate"); }, icon: "coins", accentVar: "var(--accent-yellow)" },
  { key: "industry", get label() { return i18n.t("common.theme.nav.industry"); }, icon: "factory", accentVar: "var(--accent-orange)" },
  { key: "trade", get label() { return i18n.t("common.theme.nav.trade"); }, icon: "chart-line", accentVar: "var(--accent-green)" },
  { key: "watchlist", get label() { return i18n.t("common.theme.nav.watchlist"); }, icon: "trend-up", accentVar: "var(--accent-red)" },
  { key: "contract", get label() { return i18n.t("common.theme.nav.contract"); }, icon: "file-text", accentVar: "var(--accent-purple)" },
  { key: "storage", get label() { return i18n.t("common.theme.nav.storage"); }, icon: "package", accentVar: "var(--accent-cyan)" },
];

export const TRADE_HUBS = [
  { name: "Jita", get label() { return i18n.t("common.theme.hubs.Jita"); }, color: "#22d3ee" },
  { name: "Amarr", get label() { return i18n.t("common.theme.hubs.Amarr"); }, color: "#f5b82e" },
  { name: "Dodixie", get label() { return i18n.t("common.theme.hubs.Dodixie"); }, color: "#34d399" },
  { name: "Rens", get label() { return i18n.t("common.theme.hubs.Rens"); }, color: "#fb923c" },
  { name: "Hek", get label() { return i18n.t("common.theme.hubs.Hek"); }, color: "#ff4d5a" },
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
