/**
 * 全局壳层状态（Zustand）：主题、莱茵选项、导航、侧栏折叠、AI 边栏、价格时效、Toast、UI 布局持久化与 SSE 同步。
 */

import { create } from "zustand";
import { apiGet, apiSend } from "../lib/api";
import {
  type AccentId,
  type BgMode,
  type LogoStyle,
  type NavKey,
  RHINE_DEFAULTS,
  type RhineOptions,
  resolveThemeId,
  type ThemeId,
  type TransitionMode,
} from "../theme/tokens";

export interface ToastItem {
  id: string;
  title: string;
  message: string;
  level: "info" | "success" | "warning" | "error";
  createdAt: number;
}

export interface PriceFreshness {
  level: "fresh" | "warn" | "stale";
  color: "green" | "yellow" | "red";
  minutes_ago: number | null;
  label: string;
  fetch_time: number;
  bj_time: string;
}

export interface SyncDomain {
  domain: string;
  label: string;
  last_updated: string | null;
  stale: boolean;
  summary: string;
}

export interface JobSnapshot {
  id: string;
  kind: string;
  title: string;
  status: string;
  current: number;
  total: number;
  message: string;
  error?: string;
}

export type ActiveGlobalDialog =
  | null
  | "settings"
  | "init-wizard"
  | "char-settings"
  | "hangar-settings";

interface ShellState {
  initialized: boolean;
  themeId: ThemeId;
  rhine: RhineOptions;
  fontSize: number;
  activeNav: NavKey;
  transitionTick: number;
  navCollapsed: boolean;
  aiOpen: boolean;
  aiWidth: number;
  pinnedOnTop: boolean;
  autoUpdateEnabled: boolean;
  updateInterval: number;
  updateRegions: string[];
  priceFreshness: PriceFreshness;
  syncDomains: SyncDomain[];
  statusText: string;
  activeJob: JobSnapshot | null;
  toasts: ToastItem[];
  uiLayout: Record<string, unknown>;
  activeDialog: ActiveGlobalDialog;
  settingsInitialTab: number;
  splashVisible: boolean;
  eventVersion: Record<string, number>;
  settingsRaw: Record<string, unknown>;
  aiAlertBadge: number;
  pendingAiPrompt: string | null;

  hydrate: () => Promise<void>;
  setNav: (nav: NavKey) => void;
  toggleNavCollapsed: () => void;
  toggleAi: () => void;
  setAiOpen: (open: boolean) => void;
  setAiWidth: (w: number) => void;
  askAi: (prompt: string) => void;
  consumePendingAiPrompt: () => string | null;
  setThemeId: (id: ThemeId) => void;
  setRhineOption: <K extends keyof RhineOptions>(key: K, value: RhineOptions[K]) => void;
  setFontSize: (px: number) => void;
  setPinnedOnTop: (val: boolean) => void;
  toggleAutoUpdate: () => void;
  toggleRegion: (region: string) => void;
  setStatusText: (text: string) => void;
  setActiveJob: (job: JobSnapshot | null) => void;
  pushToast: (title: string, message: string, level?: ToastItem["level"]) => void;
  dismissToast: (id: string) => void;
  triggerTransitionPreview: () => void;
  openDialog: (dlg: ActiveGlobalDialog, settingsTab?: number) => void;
  closeDialog: () => void;
  setSplashVisible: (visible: boolean) => void;
  getUiLayout: <T>(key: string, fallback: T) => T;
  setUiLayout: (key: string, value: unknown) => void;
  bumpEvent: (name: string) => void;
  setPriceFreshness: (f: PriceFreshness) => void;
  setSyncDomains: (domains: SyncDomain[]) => void;
  setAiAlertBadge: (n: number) => void;
}

function applyDomTheme(themeId: ThemeId, accent: AccentId, fontSize: number) {
  const root = document.documentElement;
  root.setAttribute("data-theme", themeId);
  root.setAttribute("data-accent", accent);
  root.style.setProperty("--base-font-px", `${fontSize}px`);
  root.style.setProperty("--font-scale", String((fontSize / 13).toFixed(3)));
}

let toastSeq = 0;

const NOISY_PROGRESS_TERMS = ["初始化数据库", "获取基准价格", "正在更新", "拉取"];

export function isNoisyProgressMessage(msg: string): boolean {
  const trimmed = msg.trim();
  if (!trimmed || trimmed === "就绪") return true;
  if (trimmed.endsWith("...") || trimmed.endsWith("…")) return true;
  return NOISY_PROGRESS_TERMS.some((term) => trimmed.includes(term));
}

export const useShellStore = create<ShellState>((set, get) => ({
  initialized: false,
  themeId: "rhine-lab-dark",
  rhine: { ...RHINE_DEFAULTS },
  fontSize: 13,
  activeNav: "query",
  transitionTick: 0,
  navCollapsed: false,
  aiOpen: false,
  aiWidth: 380,
  pinnedOnTop: false,
  autoUpdateEnabled: true,
  updateInterval: 30,
  updateRegions: ["Jita"],
  priceFreshness: {
    level: "stale",
    color: "red",
    minutes_ago: null,
    label: "检测中...",
    fetch_time: 0,
    bj_time: "",
  },
  syncDomains: [],
  statusText: "就绪",
  activeJob: null,
  toasts: [],
  uiLayout: {},
  activeDialog: null,
  settingsInitialTab: 0,
  splashVisible: false,
  eventVersion: {},
  settingsRaw: {},
  aiAlertBadge: 0,
  pendingAiPrompt: null,

  hydrate: async () => {
    try {
      const [settings, status] = await Promise.all([
        apiGet<Record<string, unknown>>("/api/system/settings"),
        apiGet<{ price_freshness: PriceFreshness; sync_domains: SyncDomain[] }>("/api/system/status"),
      ]);
      const themeId = resolveThemeId(String(settings.theme ?? "rhine-lab-dark"));
      const rawRhine = (settings.rhine as Partial<RhineOptions>) || {};
      const rhine: RhineOptions = {
        accent: (rawRhine.accent as AccentId) || "orange",
        bg_mode: (rawRhine.bg_mode as BgMode) || "horizon",
        transition: (rawRhine.transition as TransitionMode) || "iris",
        logo_style: (rawRhine.logo_style as LogoStyle) || "cell",
        splash_enabled: rawRhine.splash_enabled ?? true,
        toast_enabled: rawRhine.toast_enabled ?? true,
      };
      const fontSize = Math.min(20, Math.max(10, Number(settings.font_size ?? 13) || 13));
      const uiLayout = (settings.ui_layout as Record<string, unknown>) || {};
      const navCollapsed = Boolean(uiLayout["shell.nav_collapsed"]);
      const aiWidth = Math.min(640, Math.max(300, Number(uiLayout["shell.ai_width"] ?? 380) || 380));
      applyDomTheme(themeId, rhine.accent, fontSize);
      set({
        initialized: true,
        themeId,
        rhine,
        fontSize,
        uiLayout,
        navCollapsed,
        aiWidth,
        autoUpdateEnabled: Boolean(settings.auto_update_enabled ?? true),
        updateInterval: Number(settings.update_interval ?? 30),
        updateRegions: Array.isArray(settings.update_regions) ? (settings.update_regions as string[]) : ["Jita"],
        priceFreshness: status.price_freshness,
        syncDomains: status.sync_domains ?? [],
        settingsRaw: settings,
      });
    } catch (err) {
      applyDomTheme("rhine-lab-dark", "orange", 13);
      set({ initialized: true, statusText: `初始化读取设置失败: ${String(err)}` });
    }
  },

  setNav: (nav) => {
    const prev = get().activeNav;
    if (prev === nav) return;
    set((s) => ({ activeNav: nav, transitionTick: s.transitionTick + 1 }));
  },

  toggleNavCollapsed: () => {
    const next = !get().navCollapsed;
    set({ navCollapsed: next });
    get().setUiLayout("shell.nav_collapsed", next);
  },

  toggleAi: () => set((s) => ({ aiOpen: !s.aiOpen })),
  setAiOpen: (open) => set({ aiOpen: open }),
  setAiWidth: (w) => {
    const clamped = Math.min(640, Math.max(300, Math.round(w)));
    set({ aiWidth: clamped });
    get().setUiLayout("shell.ai_width", clamped);
  },
  askAi: (prompt) => set({ aiOpen: true, pendingAiPrompt: prompt }),
  consumePendingAiPrompt: () => {
    const p = get().pendingAiPrompt;
    if (p !== null) set({ pendingAiPrompt: null });
    return p;
  },

  setThemeId: (id) => {
    const { rhine, fontSize } = get();
    applyDomTheme(id, rhine.accent, fontSize);
    set({ themeId: id });
    void apiSend("PATCH", "/api/system/settings", { theme: id });
  },

  setRhineOption: (key, value) => {
    const { themeId, rhine, fontSize } = get();
    const nextRhine = { ...rhine, [key]: value };
    applyDomTheme(themeId, nextRhine.accent, fontSize);
    set({ rhine: nextRhine });
    void apiSend("PATCH", "/api/system/settings", { rhine: { [key]: value } });
  },

  setFontSize: (px) => {
    const clamped = Math.min(20, Math.max(10, Math.round(px)));
    const { themeId, rhine } = get();
    applyDomTheme(themeId, rhine.accent, clamped);
    set({ fontSize: clamped });
    void apiSend("PATCH", "/api/system/settings", { font_size: clamped });
  },

  setPinnedOnTop: (val) => set({ pinnedOnTop: val }),

  toggleAutoUpdate: () => {
    const next = !get().autoUpdateEnabled;
    set({ autoUpdateEnabled: next });
    void apiSend("PATCH", "/api/system/settings", { auto_update_enabled: next });
    get().pushToast("自动更新", next ? "已开启行情自动更新" : "已暂停行情自动更新", "info");
  },

  toggleRegion: (region) => {
    const current = get().updateRegions;
    let next = current.includes(region) ? current.filter((r) => r !== region) : [...current, region];
    if (next.length === 0) next = ["Jita"];
    set({ updateRegions: next });
    void apiSend("PATCH", "/api/system/settings", { update_regions: next });
  },

  setStatusText: (text) => set({ statusText: text }),
  setActiveJob: (job) => set({ activeJob: job }),

  pushToast: (title, message, level = "info") => {
    if (!get().rhine.toast_enabled) return;
    if (level === "info" && isNoisyProgressMessage(message)) return;
    const now = Date.now();
    set((s) => {
      const dup = s.toasts.some((t) => t.title === title && t.message === message);
      if (dup) return s;
      const item: ToastItem = { id: `t_${++toastSeq}`, title, message, level, createdAt: now };
      return { toasts: [item, ...s.toasts].slice(0, 3) };
    });
  },

  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
  triggerTransitionPreview: () => set((s) => ({ transitionTick: s.transitionTick + 1 })),
  openDialog: (dlg, settingsTab = 0) => set({ activeDialog: dlg, settingsInitialTab: settingsTab }),
  closeDialog: () => set({ activeDialog: null }),
  setSplashVisible: (visible) => set({ splashVisible: visible }),

  getUiLayout: <T,>(key: string, fallback: T): T => {
    const v = get().uiLayout[key];
    return v === undefined ? fallback : (v as T);
  },

  setUiLayout: (key, value) => {
    set((s) => ({ uiLayout: { ...s.uiLayout, [key]: value } }));
    void apiSend("PUT", `/api/system/ui-layout/${encodeURIComponent(key)}`, { value });
  },

  bumpEvent: (name) =>
    set((s) => ({ eventVersion: { ...s.eventVersion, [name]: (s.eventVersion[name] || 0) + 1 } })),
  setPriceFreshness: (f) => set({ priceFreshness: f }),
  setSyncDomains: (domains) => set({ syncDomains: domains }),
  setAiAlertBadge: (n) => set({ aiAlertBadge: n }),
}));
