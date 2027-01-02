/**
 * 全局壳层状态（Zustand）：主题、莱茵选项、导航、侧栏折叠、AI 边栏与上下文胶囊、价格时效、Toast、UI 布局持久化与 SSE 同步。
 */

import { create } from "zustand";
import i18n from "../i18n";
import { applyAppLanguage } from "../i18n";
import { isAiPopoutAlive, publishAiBridge } from "../lib/aiBridge";
import { apiGet, apiSend } from "../lib/api";
import { useOnboardingStore } from "./useOnboardingStore";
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
  level: "fresh" | "warn" | "stale" | "none";
  color: "green" | "yellow" | "red" | "gray";
  minutes_ago: number | null;
  label: string;
  fetch_time: number;
  bj_time: string;
}

export interface SyncDomain {
  key?: string;
  domain: string;
  label: string;
  source?: string;
  description?: string;
  last_updated: string | null;
  isFresh?: boolean;
  stale: boolean;
  ageText?: string;
  ttlSeconds?: number;
  autoEnabled?: boolean;
  nextDueSeconds?: number;
  options?: Record<string, unknown>;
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
  cancelled?: boolean;
}

import type { AiContextPill } from "../types/aiContext";

export type { AiContextPill };

export type ActiveGlobalDialog =
  | null
  | "settings"
  | "sync-config"
  | "init-wizard"
  | "char-settings"
  | "hangar-settings"
  | "about";

const MAX_AI_CONTEXT_PILLS = 8;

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
  aiConfigured: boolean;
  aiContextPills: AiContextPill[];
  aiExecutionMode: "confirm" | "auto";
  aiPendingFilter: { nav: NavKey; filters?: Record<string, unknown>; entity?: Record<string, unknown>; ts: number } | null;
  pinnedOnTop: boolean;
  autoUpdateEnabled: boolean;
  updateInterval: number;
  autoUpdateInterval: number;
  updateRegions: string[];
  priceFreshness: PriceFreshness;
  syncDomains: SyncDomain[];
  statusText: string;
  activeJobs: Record<string, JobSnapshot>;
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
  setAiConfigured: (configured: boolean) => void;
  setAiExecutionMode: (mode: "confirm" | "auto") => void;
  setAiPendingFilter: (payload: { nav: NavKey; filters?: Record<string, unknown>; entity?: Record<string, unknown>; ts: number } | null) => void;
  addAiContextPill: (pill: AiContextPill) => void;
  removeAiContextPill: (id: string) => void;
  clearAiContextPills: () => void;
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
  upsertActiveJob: (job: JobSnapshot) => void;
  removeActiveJob: (id: string) => void;
  reconcileActiveJobs: (jobs: JobSnapshot[]) => void;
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
  confirmDialog: ConfirmDialogState;
  openConfirm: (opts: ConfirmDialogOptions) => Promise<boolean>;
  resolveConfirm: (ok: boolean) => void;
}

export interface ConfirmDialogOptions {
  title?: string;
  message: string;
  confirmText?: string;
  cancelText?: string;
  danger?: boolean;
}

interface ConfirmDialogState extends ConfirmDialogOptions {
  open: boolean;
  resolve: ((ok: boolean) => void) | null;
}

const THEME_CACHE_KEY = "rhine_theme_cache";

const _VALID_ACCENTS = new Set<AccentId>(["orange", "green", "blue", "crimson"]);

function readCachedTheme(): { themeId: ThemeId; accent: AccentId; fontSize: number } {
  let cached: { themeId?: string; accent?: string; fontSize?: number } | null = null;
  try {
    const raw = window.localStorage.getItem(THEME_CACHE_KEY);
    if (raw) cached = JSON.parse(raw) as { themeId?: string; accent?: string; fontSize?: number };
  } catch {
    cached = null;
  }
  const params = typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
  const urlTheme = params?.get("_theme") || null;
  const urlAccent = params?.get("_accent") || null;
  const domTheme = typeof document !== "undefined" ? document.documentElement.getAttribute("data-theme") : null;
  const domAccent = typeof document !== "undefined" ? document.documentElement.getAttribute("data-accent") : null;
  const themeId = resolveThemeId(String(urlTheme || domTheme || cached?.themeId || "rhine-lab-dark"));
  const candidateAccent = String(urlAccent || domAccent || cached?.accent || RHINE_DEFAULTS.accent) as AccentId;
  const accent = _VALID_ACCENTS.has(candidateAccent) ? candidateAccent : RHINE_DEFAULTS.accent;
  const fontSize = Math.max(10, Math.min(20, Number(cached?.fontSize ?? 13) || 13));
  return { themeId, accent, fontSize };
}

function applyDomTheme(themeId: ThemeId, accent: AccentId, fontSize: number) {
  const root = document.documentElement;
  root.setAttribute("data-theme", themeId);
  root.setAttribute("data-accent", accent);
  root.style.backgroundColor = themeId.includes("light") ? "#f3f0e8" : "#0d1015";
  root.style.setProperty("--base-font-px", `${fontSize}px`);
  root.style.setProperty("--font-scale", String((fontSize / 13).toFixed(3)));
  const bootStyle = document.getElementById("rhine-boot-bg");
  if (bootStyle) bootStyle.remove();
  try {
    window.localStorage.setItem(THEME_CACHE_KEY, JSON.stringify({ themeId, accent, fontSize }));
  } catch {
    // ignore storage errors
  }
}

let toastSeq = 0;

const NOISY_PROGRESS_TERMS = ["初始化数据库", "获取基准价格", "正在更新", "拉取"];

export function isNoisyProgressMessage(msg: string): boolean {
  const trimmed = msg.trim();
  if (!trimmed || trimmed === "就绪") return true;
  if (trimmed.endsWith("...") || trimmed.endsWith("…")) return true;
  return NOISY_PROGRESS_TERMS.some((term) => trimmed.includes(term));
}

function pickPrimaryActiveJob(jobs: Record<string, JobSnapshot>): JobSnapshot | null {
  const running = Object.values(jobs).filter((j) => j.status === "running");
  if (running.length > 0) return running[running.length - 1];
  const all = Object.values(jobs);
  return all.length > 0 ? all[all.length - 1] : null;
}

function normalizeIntervalMinutes(raw: unknown, fallback = 30): number {
  const n = Number(raw);
  if (!Number.isFinite(n)) return fallback;
  return Math.max(0, Math.min(1440, Math.round(n)));
}

const AI_WIDTH_CACHE_KEY = "eve_ai_width";
const ACTIVE_NAV_CACHE_KEY = "eve_active_nav";
const _VALID_NAV_KEYS = new Set<NavKey>(["dashboard", "query", "estimate", "industry", "trade", "watchlist", "contract", "storage"]);

/** 从 localStorage 读取上次停留的合法导航页，失败或非法时回退到 dashboard。 */
export function readCachedNav(): NavKey {
  if (typeof window === "undefined") return "dashboard";
  try {
    const raw = window.localStorage.getItem(ACTIVE_NAV_CACHE_KEY);
    if (raw && _VALID_NAV_KEYS.has(raw as NavKey)) return raw as NavKey;
  } catch {
    // ignore storage errors
  }
  return "dashboard";
}

function readCachedAiWidth(): number {
  if (typeof window === "undefined") return 420;
  try {
    const raw = Number(window.localStorage.getItem(AI_WIDTH_CACHE_KEY));
    if (Number.isFinite(raw) && raw >= 340) return Math.min(1400, Math.round(raw));
  } catch {
    // ignore storage errors
  }
  return 420;
}

const _initTheme = typeof window !== "undefined" ? readCachedTheme() : { themeId: "rhine-lab-dark" as ThemeId, accent: RHINE_DEFAULTS.accent, fontSize: 13 };
if (typeof document !== "undefined") {
  applyDomTheme(_initTheme.themeId, _initTheme.accent, _initTheme.fontSize);
}

export const useShellStore = create<ShellState>((set, get) => ({
  initialized: false,
  themeId: _initTheme.themeId,
  rhine: { ...RHINE_DEFAULTS, accent: _initTheme.accent },
  fontSize: _initTheme.fontSize,
  confirmDialog: { open: false, message: "", resolve: null },
  openConfirm: (opts) =>
    new Promise<boolean>((resolve) => {
      const prev = get().confirmDialog.resolve;
      if (prev) prev(false);
      set({
        confirmDialog: {
          open: true,
          title: opts.title ?? i18n.t("store.confirmTitle"),
          message: opts.message,
          confirmText: opts.confirmText ?? i18n.t("store.confirmOk"),
          cancelText: opts.cancelText ?? i18n.t("store.confirmCancel"),
          danger: Boolean(opts.danger),
          resolve,
        },
      });
    }),
  resolveConfirm: (ok) => {
    const r = get().confirmDialog.resolve;
    set({ confirmDialog: { open: false, message: "", resolve: null } });
    if (r) r(ok);
  },
  activeNav: readCachedNav(),
  transitionTick: 0,
  navCollapsed: false,
  aiOpen: false,
  aiWidth: readCachedAiWidth(),
  aiConfigured: false,
  aiContextPills: [],
  aiExecutionMode: "confirm",
  aiPendingFilter: null,
  pinnedOnTop: false,
  autoUpdateEnabled: true,
  updateInterval: 30,
  autoUpdateInterval: 30,
  updateRegions: ["Jita"],
  priceFreshness: {
    level: "stale",
    color: "red",
    minutes_ago: null,
    label: i18n.t("common.shell.checking"),
    fetch_time: 0,
    bj_time: "",
  },
  syncDomains: [],
  statusText: "",
  activeJobs: {},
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

  /** 拉取设置、系统状态与 AI 配置并同步主题与壳层属性。 */
  hydrate: async () => {
    try {
      const isToolWindow = typeof window !== "undefined" && window.location.pathname.startsWith("/window/");
      const [settings, status, aiCfg] = await Promise.all([
        apiGet<Record<string, unknown>>("/api/system/settings"),
        apiGet<{
          price_freshness: PriceFreshness;
          sync_domains: SyncDomain[];
          auto_update_interval?: number;
          update_interval?: number;
          ai_configured?: boolean;
        }>("/api/system/status"),
        isToolWindow ? Promise.resolve(null) : apiGet<{ configured?: boolean }>("/api/ai/config").catch(() => null),
      ]);
      const themeId = resolveThemeId(String(settings.theme ?? "rhine-lab-dark"));
      const rawRhine = (settings.rhine as Partial<RhineOptions>) || {};
      const rhine: RhineOptions = {
        accent: (rawRhine.accent as AccentId) || "orange",
        bg_mode: (rawRhine.bg_mode as BgMode) || "horizon",
        transition: (rawRhine.transition as TransitionMode) || "iris",
        logo_style: (rawRhine.logo_style as LogoStyle) || "cell",
        splash_enabled: rawRhine.splash_enabled ?? false,
        toast_enabled: rawRhine.toast_enabled ?? true,
      };
      const fontSize = Math.min(20, Math.max(10, Number(settings.font_size ?? 13) || 13));
      const uiLayout = (settings.ui_layout as Record<string, unknown>) || {};
      const navCollapsed = Boolean(uiLayout["shell.nav_collapsed"]);
      const rawSavedWidth = Number(uiLayout["shell.ai_width"] ?? readCachedAiWidth());
      const aiWidth = Math.min(1400, Math.max(340, Number.isFinite(rawSavedWidth) ? rawSavedWidth : 420));
      const interval = normalizeIntervalMinutes(
        status.auto_update_interval ?? status.update_interval ?? settings.update_interval ?? 30
      );
      const aiConfigured =
        typeof aiCfg?.configured === "boolean"
          ? aiCfg.configured
          : typeof status.ai_configured === "boolean"
          ? status.ai_configured
          : get().aiConfigured;
      applyDomTheme(themeId, rhine.accent, fontSize);
      applyAppLanguage(settings.language);
      useOnboardingStore.getState().hydrateFromUiLayout(uiLayout);
      set({
        initialized: true,
        themeId,
        rhine,
        fontSize,
        uiLayout,
        navCollapsed,
        aiWidth,
        aiConfigured,
        autoUpdateEnabled: Boolean(settings.auto_update_enabled ?? true),
        updateInterval: interval,
        autoUpdateInterval: interval,
        updateRegions: Array.isArray(settings.update_regions)
          ? settings.update_regions.map((r) => String(r))
          : ["Jita"],
        priceFreshness: status.price_freshness,
        syncDomains: status.sync_domains ?? [],
        settingsRaw: settings,
      });
    } catch (err) {
      set({ initialized: true, statusText: i18n.t("store.settingsInitFailed", { error: String(err) }) });
    }
  },

  setNav: (nav) => {
    const prev = get().activeNav;
    if (prev === nav) return;
    try {
      window.localStorage.setItem(ACTIVE_NAV_CACHE_KEY, nav);
    } catch {
      // ignore storage errors
    }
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
    const clamped = Math.min(1400, Math.max(340, Math.round(w)));
    set({ aiWidth: clamped });
    try {
      window.localStorage.setItem(AI_WIDTH_CACHE_KEY, String(clamped));
    } catch {
      // ignore storage errors
    }
    get().setUiLayout("shell.ai_width", clamped);
  },
  setAiConfigured: (configured) => set({ aiConfigured: configured }),
  setAiExecutionMode: (mode) => set({ aiExecutionMode: mode }),
  setAiPendingFilter: (payload) => set({ aiPendingFilter: payload }),

  /** 添加 `@` 实体上下文胶囊：按 id 去重，容量上限 8 个（超出时淘汰最早条目）。 */
  addAiContextPill: (pill) => {
    if (!pill.id) return;
    set((s) => {
      const idx = s.aiContextPills.findIndex((p) => p.id === pill.id);
      if (idx >= 0) {
        const next = [...s.aiContextPills];
        next[idx] = pill;
        return { aiContextPills: next };
      }
      const next = [...s.aiContextPills, pill];
      return {
        aiContextPills:
          next.length > MAX_AI_CONTEXT_PILLS
            ? next.slice(next.length - MAX_AI_CONTEXT_PILLS)
            : next,
      };
    });
  },

  removeAiContextPill: (id) =>
    set((s) => ({ aiContextPills: s.aiContextPills.filter((p) => p.id !== id) })),

  clearAiContextPills: () => set({ aiContextPills: [] }),

  askAi: (prompt) => {
    const inAiPopout =
      typeof window !== "undefined" && window.location.pathname.startsWith("/window/ai");
    if (!inAiPopout && isAiPopoutAlive()) {
      publishAiBridge({
        type: "ai_ask_prompt",
        prompt,
        pills: get().aiContextPills,
        ts: Date.now(),
      });
      set({ aiContextPills: [] });
      return;
    }
    set({ aiOpen: true, pendingAiPrompt: prompt });
  },
  consumePendingAiPrompt: () => {
    const p = get().pendingAiPrompt;
    if (p !== null) set({ pendingAiPrompt: null });
    return p;
  },

  setThemeId: (id) => {
    const { themeId: prevId, rhine, fontSize } = get();
    applyDomTheme(id, rhine.accent, fontSize);
    set({ themeId: id });
    void apiSend("PATCH", "/api/system/settings", { theme: id }).catch((err) => {
      if (get().themeId === id) {
        applyDomTheme(prevId, get().rhine.accent, get().fontSize);
        set({ themeId: prevId });
      }
      get().pushToast(i18n.t("store.settingsSaveFailed", { error: String(err) }), "", "error");
    });
  },

  setRhineOption: (key, value) => {
    const { themeId, rhine: prevRhine, fontSize } = get();
    const nextRhine = { ...prevRhine, [key]: value };
    applyDomTheme(themeId, nextRhine.accent, fontSize);
    set({ rhine: nextRhine });
    void apiSend("PATCH", "/api/system/settings", { rhine: { [key]: value } }).catch((err) => {
      if (get().rhine[key] === value) {
        const reverted = { ...get().rhine, [key]: prevRhine[key] };
        applyDomTheme(get().themeId, reverted.accent, get().fontSize);
        set({ rhine: reverted });
      }
      get().pushToast(i18n.t("store.settingsSaveFailed", { error: String(err) }), "", "error");
    });
  },

  setFontSize: (px) => {
    const clamped = Math.min(20, Math.max(10, Math.round(px)));
    const { themeId, rhine, fontSize: prevSize } = get();
    applyDomTheme(themeId, rhine.accent, clamped);
    set({ fontSize: clamped });
    void apiSend("PATCH", "/api/system/settings", { font_size: clamped }).catch((err) => {
      if (get().fontSize === clamped) {
        applyDomTheme(get().themeId, get().rhine.accent, prevSize);
        set({ fontSize: prevSize });
      }
      get().pushToast(i18n.t("store.settingsSaveFailed", { error: String(err) }), "", "error");
    });
  },

  setPinnedOnTop: (val) => set({ pinnedOnTop: val }),

  toggleAutoUpdate: () => {
    const prev = get().autoUpdateEnabled;
    const next = !prev;
    const interval = get().autoUpdateInterval;
    set({ autoUpdateEnabled: next });
    void apiSend("PATCH", "/api/system/settings", { auto_update_enabled: next })
      .then(() => {
        get().pushToast(
          i18n.t("store.autoUpdateTitle"),
          next && interval > 0 ? i18n.t("store.autoUpdateOn", { minutes: interval }) : i18n.t("store.autoUpdateOff"),
          "info"
        );
      })
      .catch((err) => {
        if (get().autoUpdateEnabled === next) {
          set({ autoUpdateEnabled: prev });
        }
        get().pushToast(i18n.t("store.settingsSaveFailed", { error: String(err) }), "", "error");
      });
  },

  /** 切换指定行情更新区域，允许取消全部区域形成空数组。 */
  toggleRegion: (region) => {
    const current = get().updateRegions;
    const next = current.includes(region) ? current.filter((r) => r !== region) : [...current, region];
    set({ updateRegions: next });
    void apiSend("PATCH", "/api/system/settings", { update_regions: next }).catch((err) => {
      if (get().updateRegions === next) {
        set({ updateRegions: current });
      }
      get().pushToast(i18n.t("store.settingsSaveFailed", { error: String(err) }), "", "error");
    });
  },

  setStatusText: (text) => set({ statusText: text }),
  setActiveJob: (job) => {
    if (!job) {
      set({ activeJobs: {}, activeJob: null });
      return;
    }
    const next = { ...get().activeJobs, [job.id]: job };
    set({ activeJobs: next, activeJob: pickPrimaryActiveJob(next) });
  },
  upsertActiveJob: (job) => {
    const next = { ...get().activeJobs, [job.id]: job };
    set({ activeJobs: next, activeJob: pickPrimaryActiveJob(next) });
  },
  removeActiveJob: (id) => {
    const current = get().activeJobs;
    if (!(id in current)) return;
    const next = { ...current };
    delete next[id];
    set({ activeJobs: next, activeJob: pickPrimaryActiveJob(next) });
  },
  reconcileActiveJobs: (jobs) => {
    const next: Record<string, JobSnapshot> = {};
    for (const job of jobs) {
      if (job.status === "running" && job.id) {
        next[job.id] = job;
      }
    }
    set({ activeJobs: next, activeJob: pickPrimaryActiveJob(next) });
  },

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
    void apiSend("PUT", `/api/system/ui-layout/${encodeURIComponent(key)}`, { value }).catch(() => {
      // 持久化失败时不阻断当前布局交互，避免 unhandled rejection
    });
  },

  bumpEvent: (name) =>
    set((s) => ({ eventVersion: { ...s.eventVersion, [name]: (s.eventVersion[name] || 0) + 1 } })),
  setPriceFreshness: (f) => set({ priceFreshness: f }),
  setSyncDomains: (domains) => set({ syncDomains: domains }),
  setAiAlertBadge: (n) => set({ aiAlertBadge: n }),
}));
