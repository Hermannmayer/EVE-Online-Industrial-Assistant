/** 独立工具窗口复用池：负责工具窗创建、复用、置顶、热键估价窗切换与销毁。 */

import { BrowserWindow, screen, shell } from "electron";
import { safeOrigin } from "./app-protocol";
import { WindowStateStore, resolveToolBounds } from "./window-state";

interface ToolEntry { window: BrowserWindow; url: string; onTop: boolean; }
const REUSABLE_TOOL_KEYS = new Set(["procurement", "launcher", "trade-cart", "manufacturable", "ai-assistant", "appraisal"]);

export interface ToolWindowPoolCallbacks {
  pageUrl: string;
  icon?: string;
  prefs: () => Electron.WebPreferences;
  guardNavigation: (win: BrowserWindow) => void;
  saveState: () => void;
  broadcastEvent: (channel: string, payload: unknown, exclude?: Electron.WebContents) => void;
  isDestroying: () => boolean;
}

export class ToolWindowPool {
  private readonly tools = new Map<string, ToolEntry>();
  private lastAppraisalClip = "";
  constructor(private readonly store: WindowStateStore, private readonly cb: ToolWindowPoolCallbacks) {}

  get entries(): Map<string, ToolEntry> { return this.tools; }

  private applyOnTop(key: string, win: BrowserWindow, top: boolean): void {
    if (top && key === "appraisal") win.setAlwaysOnTop(true, "screen-saver");
    else win.setAlwaysOnTop(Boolean(top));
  }

  private persistToolOnTop(key: string, win: BrowserWindow, onTop: boolean): void {
    const saved = this.store.getToolState(key);
    const bounds = saved && Number.isFinite(saved.width) && Number.isFinite(saved.height)
      ? { x: saved.x ?? 0, y: saved.y ?? 0, width: saved.width, height: saved.height }
      : win.getBounds();
    this.store.updateToolBounds(key, bounds, onTop);
    this.cb.saveState();
  }
  getAllWindows(): BrowserWindow[] { return Array.from(this.tools.values(), (e) => e.window); }
  getOpenToolKeys(): string[] {
    return Array.from(this.tools.entries()).filter(([, e]) => !e.window.isDestroyed() && e.window.isVisible()).map(([k]) => k);
  }

  openToolWindow(
    key: string,
    rawPath: string,
    title: string,
    width = 760,
    height = 620,
    onTop = false,
    options?: { showInactive?: boolean; useCursorDisplay?: boolean },
  ): object {
    if (!key) return { ok: false, error: "窗口 key 不能为空" };
    const base = new URL(this.cb.pageUrl);
    const target = new URL(rawPath.startsWith("/") ? rawPath : `/${rawPath}`, base);
    if (safeOrigin(target.toString()) !== safeOrigin(base.toString())) return { ok: false, error: "禁止打开站外工具地址" };
    const url = target.toString();
    const applyOnTop = (win: BrowserWindow, top: boolean): void => this.applyOnTop(key, win, top);
    const showWin = (win: BrowserWindow): void => { if (options?.showInactive) win.showInactive(); else { win.show(); win.focus(); } };
    const existing = this.tools.get(key);
    if (existing && !existing.window.isDestroyed()) {
      if (existing.url !== url) { void existing.window.loadURL(url); existing.url = url; }
      if (existing.window.isMinimized()) existing.window.restore();
      existing.window.setTitle(title);
      applyOnTop(existing.window, existing.onTop);
      showWin(existing.window);
      return { ok: true, reused: true, key, on_top: existing.onTop };
    }
    const saved = this.store.getToolState(key);
    const useCursor = Boolean(options?.useCursorDisplay);
    const display = !useCursor && saved && Number.isFinite(saved.x) && Number.isFinite(saved.y)
      ? screen.getDisplayNearestPoint({ x: saved.x!, y: saved.y! })
      : screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
    const bounds = resolveToolBounds(saved, width, height, display.workArea, useCursor);
    const initOnTop = typeof saved?.onTop === "boolean" ? saved.onTop : Boolean(onTop);
    const win = new BrowserWindow({
      ...bounds, minWidth: 340, minHeight: 260, title, frame: false, autoHideMenuBar: true,
      resizable: true, show: false, alwaysOnTop: initOnTop, backgroundColor: "#0d1015",
      ...(this.cb.icon ? { icon: this.cb.icon } : {}), webPreferences: this.cb.prefs(),
    });
    win.setMenuBarVisibility(false);
    this.tools.set(key, { window: win, url, onTop: initOnTop });
    const saveBounds = () => { if (!win.isDestroyed()) { this.store.updateToolBounds(key, win.getBounds(), win.isAlwaysOnTop()); this.cb.saveState(); } };
    const isReusable = REUSABLE_TOOL_KEYS.has(key);
    win.once("ready-to-show", () => showWin(win));
    win.on("show", () => this.cb.broadcastEvent("tool_window_state", { key, open: true }));
    win.on("hide", () => this.cb.broadcastEvent("tool_window_state", { key, open: false }));
    win.on("resize", saveBounds);
    win.on("move", saveBounds);
    win.on("close", (ev) => { saveBounds(); if (isReusable && !this.cb.isDestroying()) { ev.preventDefault(); win.hide(); } });
    win.on("closed", () => { if (this.tools.get(key)?.window === win) this.tools.delete(key); this.cb.broadcastEvent("tool_window_state", { key, open: false }); });
    win.webContents.on("render-process-gone", (_e, details) => { console.error(`[tool:${key}] render-process-gone: ${details.reason}`); if (!win.isDestroyed()) win.destroy(); });
    this.cb.guardNavigation(win);
    win.webContents.setWindowOpenHandler(({ url: next }) => { if (/^https?:\/\//i.test(next)) void shell.openExternal(next); return { action: "deny" }; });
    void win.loadURL(url);
    if (initOnTop) applyOnTop(win, true);
    return { ok: true, reused: false, key, on_top: initOnTop };
  }

  toggleAppraisalWindow(clipboardText: string): void {
    const existing = this.tools.get("appraisal");
    const visible = Boolean(existing && !existing.window.isDestroyed() && existing.window.isVisible());
    if (visible && clipboardText === this.lastAppraisalClip) { existing!.window.hide(); return; }
    this.lastAppraisalClip = clipboardText;
    this.openToolWindow("appraisal", "/window/appraisal", "快捷估价", 460, 520, true, { showInactive: true, useCursorDisplay: !visible });
    this.cb.broadcastEvent("appraisal_clipboard", { text: clipboardText, ts: Date.now() });
  }

  setToolWindowOnTopByInstance(win: BrowserWindow, onTop: boolean): void {
    for (const [k, e] of this.tools.entries()) {
      if (e.window !== win) continue;
      e.onTop = Boolean(onTop);
      this.applyOnTop(k, win, e.onTop);
      this.persistToolOnTop(k, win, e.onTop);
    }
  }

  closeToolWindowByInstance(win: BrowserWindow): boolean {
    for (const [k, e] of this.tools.entries()) {
      if (e.window !== win) continue;
      if (REUSABLE_TOOL_KEYS.has(k) && !this.cb.isDestroying()) { win.hide(); return true; }
      this.tools.delete(k);
      break;
    }
    return false;
  }

  setToolOnTop(key: string, onTop: boolean): object {
    const e = this.tools.get(key);
    if (!e || e.window.isDestroyed()) return { ok: false, key, on_top: false };
    e.onTop = Boolean(onTop);
    this.applyOnTop(key, e.window, e.onTop);
    this.persistToolOnTop(key, e.window, e.onTop);
    return { ok: true, key, on_top: e.onTop };
  }

  getToolOnTop(key: string): object {
    const e = this.tools.get(key);
    return { ok: true, key, on_top: Boolean(e && !e.window.isDestroyed() && e.window.isAlwaysOnTop()) };
  }

  closeToolWindow(key: string): object {
    const e = this.tools.get(key);
    this.tools.delete(key);
    this.cb.broadcastEvent("tool_window_state", { key, open: false });
    if (e && !e.window.isDestroyed()) e.window.destroy();
    return { ok: true, key };
  }

  destroyAll(): void {
    for (const e of this.tools.values()) if (!e.window.isDestroyed()) e.window.destroy();
    this.tools.clear();
  }
}
