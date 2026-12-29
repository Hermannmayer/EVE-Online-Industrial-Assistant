/**
 * 桌面原生能力桥接封装，对接 Electron 壳。
 * 浏览器模式下自动平滑降级为 window.open 与应用内提示。
 */

export interface DesktopBridgeApi {
  is_desktop?: () => Promise<boolean>;
  window_minimize?: () => Promise<{ ok: boolean }>;
  window_toggle_maximize?: () => Promise<{ ok: boolean; maximized: boolean }>;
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
  current_window_minimize?: () => Promise<{ ok: boolean }>;
  current_window_toggle_maximize?: () => Promise<{ ok: boolean; maximized: boolean }>;
  current_window_get_state?: () => Promise<{ ok: boolean; maximized: boolean; on_top: boolean; title?: string }>;
  current_window_set_on_top?: (onTop: boolean) => Promise<{ ok: boolean; on_top: boolean }>;
  current_window_close?: () => Promise<{ ok: boolean }>;
  open_external_url?: (url: string) => Promise<{ ok: boolean }>;
  open_path_in_explorer?: (path: string) => Promise<{ ok: boolean }>;
  read_clipboard?: () => Promise<{ ok: boolean; text: string }>;
  write_clipboard?: (text: string) => Promise<{ ok: boolean }>;
  set_appraisal_hotkey?: (hotkey: string) => Promise<{ accelerator: string; registered: boolean; conflict: boolean }>;
  get_appraisal_hotkey_status?: () => Promise<{ accelerator: string; registered: boolean; conflict: boolean }>;
  /** preload 注入的动态本地 API 基址（Electron 专用，可为空）。 */
  readonly apiBaseUrl?: string;
  /** preload 注入的 Sidecar 鉴权令牌（Electron 专用，可为空）。 */
  readonly apiToken?: string;
  /** Sidecar 就绪或重启换端口时推送最新地址与令牌，返回取消订阅函数。 */
  on_backend_ready?: (cb: (auth: { apiBaseUrl: string; apiToken: string }) => void) => () => void;
  /** 通过主进程 IPC 向其他已打开窗口广播事件。 */
  emit_window_event?: (channel: string, payload: unknown) => void;
  /** 查询主进程权威维护的当前可见工具窗 key 列表。 */
  get_open_tool_windows?: () => string[];
  /** 订阅主进程广播的跨窗事件，返回取消订阅函数。 */
  on_window_event?: (cb: (ev: { channel: string; payload: unknown }) => void) => () => void;
}

export interface ElectronPreloadEnv {
  apiBaseUrl?: string;
  apiToken?: string;
}

declare global {
  interface Window {
    electronDesktop?: DesktopBridgeApi;
    electronEnv?: ElectronPreloadEnv;
  }
}

export function getDesktopApi(): DesktopBridgeApi | null {
  return window.electronDesktop ?? null;
}

export function isDesktopEnv(): boolean {
  return Boolean(window.electronDesktop);
}

/** 在桌面壳或浏览器中安全打开外部 http(s) 链接。 */
export async function openExternalUrl(url: string): Promise<boolean> {
  if (!/^https?:\/\//i.test(url)) return false;
  const api = getDesktopApi();
  if (api?.open_external_url) {
    try {
      const res = await api.open_external_url(url);
      if (res?.ok) return true;
    } catch {
      // fallback to window.open
    }
  }
  const opened = window.open(url, "_blank", "noopener,noreferrer");
  return opened !== null;
}

let _liveApiBaseUrl = "";
let _liveApiToken = "";
let _backendSubscribed = false;
const _backendListeners = new Set<(auth: { apiBaseUrl: string; apiToken: string }) => void>();

function ensureBackendSubscription(): void {
  if (_backendSubscribed || typeof window === "undefined") return;
  const sub = window.electronDesktop?.on_backend_ready;
  if (!sub) return;
  _backendSubscribed = true;
  sub((auth) => {
    const nextUrl = String(auth?.apiBaseUrl ?? "").trim().replace(/\/+$/, "");
    const nextToken = String(auth?.apiToken ?? "");
    if (!nextUrl) return;
    _liveApiBaseUrl = nextUrl;
    _liveApiToken = nextToken;
    for (const listener of Array.from(_backendListeners)) {
      listener({ apiBaseUrl: nextUrl, apiToken: nextToken });
    }
  });
}

/** 仅用于单测重置动态后端凭据缓存。 */
export function _resetBackendAuthForTest(): void {
  _liveApiBaseUrl = "";
  _liveApiToken = "";
  _backendSubscribed = false;
  _backendListeners.clear();
}

export function getApiBaseUrl(): string {
  ensureBackendSubscription();
  if (_liveApiBaseUrl) return _liveApiBaseUrl;
  const raw = window.electronDesktop?.apiBaseUrl ?? window.electronEnv?.apiBaseUrl ?? "";
  return String(raw || "").trim().replace(/\/+$/, "");
}

export function getApiToken(): string {
  ensureBackendSubscription();
  if (_liveApiToken) return _liveApiToken;
  const raw = window.electronDesktop?.apiToken ?? window.electronEnv?.apiToken ?? "";
  return String(raw || "");
}

/** 订阅 Sidecar 就绪与重启换端口事件，返回取消订阅函数。 */
export function subscribeBackendReady(cb: (auth: { apiBaseUrl: string; apiToken: string }) => void): () => void {
  ensureBackendSubscription();
  _backendListeners.add(cb);
  if (_liveApiBaseUrl) {
    const snapshot = { apiBaseUrl: _liveApiBaseUrl, apiToken: _liveApiToken };
    queueMicrotask(() => {
      if (_backendListeners.has(cb)) cb(snapshot);
    });
  }
  return () => {
    _backendListeners.delete(cb);
  };
}

/** 桌面态若 Sidecar 尚未就绪则异步等待 backend_ready；支持 AbortSignal 与超时保护。 */
export function waitForBackendReady(signal?: AbortSignal, timeoutMs = 35_000): Promise<void> {
  if (typeof window === "undefined" || !isDesktopEnv() || getApiBaseUrl()) {
    return Promise.resolve();
  }
  return new Promise<void>((resolve, reject) => {
    if (signal?.aborted) {
      reject(signal.reason ?? new DOMException("Aborted", "AbortError"));
      return;
    }
    let settled = false;
    const cleanup = () => {
      clearTimeout(timer);
      unsub();
      signal?.removeEventListener("abort", onAbort);
    };
    const onAbort = () => {
      if (settled) return;
      settled = true;
      cleanup();
      reject(signal?.reason ?? new DOMException("Aborted", "AbortError"));
    };
    const unsub = subscribeBackendReady(() => {
      if (settled) return;
      settled = true;
      cleanup();
      resolve();
    });
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      cleanup();
      reject(new Error("Backend startup timed out"));
    }, timeoutMs);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

export function subscribeDesktopReady(cb: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  if (isDesktopEnv()) cb();
  return () => {};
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

/** 订阅主进程广播的指定频道跨窗事件；浏览器开发态平滑降级为空订阅。 */
export function subscribeWindowEvent(
  channel: string,
  handler: (payload: unknown) => void
): () => void {
  if (typeof window === "undefined") return () => {};
  const sub = window.electronDesktop?.on_window_event;
  if (!sub) return () => {};
  return sub((ev) => {
    if (ev?.channel === channel) handler(ev.payload);
  });
}

export function dispatchAskAiFromToolWindow(prompt: string): void {
  const text = (prompt || "").trim();
  if (!text) return;
  const emit = window.electronDesktop?.emit_window_event;
  if (emit) {
    emit("ask_ai", { prompt: text, ts: Date.now() });
    return;
  }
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

export interface HotkeyStatusResult {
  accelerator: string;
  registered: boolean;
  conflict: boolean;
}

export async function setAppraisalHotkey(hotkey: string): Promise<HotkeyStatusResult | null> {
  const api = getDesktopApi();
  if (!api?.set_appraisal_hotkey) return null;
  try {
    return await api.set_appraisal_hotkey(hotkey);
  } catch {
    return null;
  }
}

export async function getAppraisalHotkeyStatus(): Promise<HotkeyStatusResult | null> {
  const api = getDesktopApi();
  if (!api?.get_appraisal_hotkey_status) return null;
  try {
    return await api.get_appraisal_hotkey_status();
  } catch {
    return null;
  }
}

/** 将本地库旧顺序蓝图名（如「...蓝图 II」「...蓝图 S」）转为游戏内可搜索的名称（「... II 蓝图」「... S 蓝图」）。 */
export function formatBlueprintGameName(name: string): string {
  const raw = (name || "").trim();
  const m = raw.match(/^(.+)蓝图\s+(I{1,3}|S|M|L|XL)$/);
  if (m) return `${m[1].trimEnd()} ${m[2]} 蓝图`;
  return raw;
}
