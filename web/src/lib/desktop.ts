/**
 * 桌面原生能力桥接封装，兼容 Electron 与旧 pywebview 壳。
 * 浏览器模式下自动平滑降级为 window.open 与应用内提示。
 */

export type WindowResizeEdge =
  | "left"
  | "right"
  | "top"
  | "bottom"
  | "top-left"
  | "top-right"
  | "bottom-left"
  | "bottom-right";

export interface DesktopBridgeApi {
  is_desktop?: () => Promise<boolean>;
  window_minimize?: () => Promise<{ ok: boolean }>;
  window_toggle_maximize?: () => Promise<{ ok: boolean; maximized: boolean }>;
  window_begin_move?: () => Promise<{ ok: boolean; native?: boolean }>;
  window_begin_resize?: (edge: WindowResizeEdge) => Promise<{ ok: boolean }>;
  window_get_state?: () => Promise<{ ok: boolean; maximized: boolean; on_top: boolean }>;
  window_set_on_top?: (onTop: boolean) => Promise<{ ok: boolean; on_top: boolean }>;
  window_hide_to_tray?: () => Promise<{ ok: boolean }>;
  window_close?: () => Promise<{ ok: boolean }>;
  open_tool_window?: (
    key: string,
    path: string,
    title: string,
    width?: number,
    height?: number,
    onTop?: boolean
  ) => Promise<{ ok: boolean; reused?: boolean; on_top?: boolean }>;
  set_tool_on_top?: (key: string, onTop: boolean) => Promise<{ ok: boolean; on_top?: boolean }>;
  get_tool_on_top?: (key: string) => Promise<{ ok: boolean; key?: string; on_top: boolean }>;
  close_tool_window?: (key: string) => Promise<{ ok: boolean }>;
  open_external_url?: (url: string) => Promise<{ ok: boolean }>;
  open_path_in_explorer?: (path: string) => Promise<{ ok: boolean }>;
  read_clipboard?: () => Promise<{ ok: boolean; text: string }>;
  write_clipboard?: (text: string) => Promise<{ ok: boolean }>;
  /** preload 注入的动态本地 API 基址（Electron 专用，可为空）。 */
  readonly apiBaseUrl?: string;
  /** preload 注入的 Sidecar 鉴权令牌（Electron 专用，可为空）。 */
  readonly apiToken?: string;
}

export interface ElectronPreloadEnv {
  apiBaseUrl?: string;
  apiToken?: string;
}

declare global {
  interface Window {
    pywebview?: {
      api?: DesktopBridgeApi;
    };
    electronDesktop?: DesktopBridgeApi;
    electronEnv?: ElectronPreloadEnv;
  }
}

export function getDesktopApi(): DesktopBridgeApi | null {
  return window.electronDesktop ?? window.pywebview?.api ?? null;
}

export function isDesktopEnv(): boolean {
  return Boolean(window.electronDesktop || window.pywebview?.api);
}

export function getApiBaseUrl(): string {
  const raw = window.electronDesktop?.apiBaseUrl ?? window.electronEnv?.apiBaseUrl ?? "";
  return String(raw || "").trim().replace(/\/+$/, "");
}

export function getApiToken(): string {
  const raw = window.electronDesktop?.apiToken ?? window.electronEnv?.apiToken ?? "";
  return String(raw || "");
}

export function subscribeDesktopReady(cb: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  if (isDesktopEnv()) {
    cb();
    return () => {};
  }
  const handler = () => cb();
  window.addEventListener("pywebviewready", handler);
  return () => window.removeEventListener("pywebviewready", handler);
}

export async function getToolOnTop(key: string): Promise<boolean | null> {
  const api = getDesktopApi();
  if (api?.get_tool_on_top) {
    try {
      const res = await api.get_tool_on_top(key);
      if (res?.ok && typeof res.on_top === "boolean") return res.on_top;
    } catch {
      return null;
    }
  }
  return null;
}

export async function openToolWindow(
  key: string,
  path: string,
  title: string,
  width = 820,
  height = 640,
  onTop = true
): Promise<void> {
  const api = getDesktopApi();
  if (api?.open_tool_window) {
    await api.open_tool_window(key, path, title, width, height, onTop);
    return;
  }
  const features = `popup=yes,width=${width},height=${height},resizable=yes,scrollbars=yes`;
  const url = new URL(path, window.location.origin);
  const themeId = document.documentElement.getAttribute("data-theme");
  const accent = document.documentElement.getAttribute("data-accent");
  if (themeId) url.searchParams.set("_theme", themeId);
  if (accent) url.searchParams.set("_accent", accent);
  window.open(`${url.pathname}${url.search}${url.hash}`, `eve_tool_${key}`, features);
}

export async function setToolOnTop(key: string, onTop: boolean): Promise<boolean> {
  const api = getDesktopApi();
  if (api?.set_tool_on_top) {
    const res = await api.set_tool_on_top(key, onTop);
    return Boolean(res?.ok);
  }
  return false;
}

export async function closeToolWindow(key: string): Promise<void> {
  const api = getDesktopApi();
  if (api?.close_tool_window) {
    await api.close_tool_window(key);
    return;
  }
  window.close();
}

export function dispatchAskAiFromToolWindow(prompt: string): void {
  const text = (prompt || "").trim();
  if (!text) return;
  try {
    window.localStorage.setItem(
      "eve_ask_ai_bridge",
      JSON.stringify({ prompt: text, ts: Date.now() })
    );
  } catch {
    // ignore storage errors
  }
}

export async function copyToClipboard(text: string): Promise<boolean> {
  const api = getDesktopApi();
  if (api?.write_clipboard) {
    try {
      const res = await api.write_clipboard(text);
      if (res?.ok) return true;
    } catch {
      // fallback to browser clipboard
    }
  }
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  }
}

export async function readFromClipboard(): Promise<string> {
  const api = getDesktopApi();
  if (api?.read_clipboard) {
    try {
      const res = await api.read_clipboard();
      if (res?.ok && typeof res.text === "string") return res.text;
    } catch {
      // fallback to browser clipboard
    }
  }
  try {
    return await navigator.clipboard.readText();
  } catch {
    return "";
  }
}

/** 将本地库旧顺序蓝图名（如「...蓝图 II」「...蓝图 S」）转为游戏内可搜索的名称（「... II 蓝图」「... S 蓝图」）。 */
export function formatBlueprintGameName(name: string): string {
  const raw = (name || "").trim();
  const m = raw.match(/^(.+)蓝图\s+(I{1,3}|S|M|L|XL)$/);
  if (m) return `${m[1].trimEnd()} ${m[2]} 蓝图`;
  return raw;
}
