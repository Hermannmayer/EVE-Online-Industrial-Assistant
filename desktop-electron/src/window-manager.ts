/** 主窗口与工具窗管理器：维护主窗生命周期与状态持久化，独立工具窗委托给 ToolWindowPool。 */

import { BrowserWindow, screen, shell } from "electron";
import { readThemeStyle, safeOrigin } from "./app-protocol";
import { ToolWindowPool } from "./tool-window-pool";
import { WindowStateStore, clampMainBounds } from "./window-state";

export interface WindowManagerOptions {
  pageUrl: string; apiBaseUrl: string; token: string; preload: string; stateFile: string;
  userDataDir?: string; icon?: string; trayHibernateDelayMs?: number;
  isDrainingOrTerminated?: () => boolean;
  onHibernate?: () => void;
}

export class WindowManager {
  private main: BrowserWindow | null = null;
  private trayHibernateTimer: NodeJS.Timeout | null = null;
  private readonly store: WindowStateStore;
  private readonly toolPool: ToolWindowPool;
  private readonly isDrainingFn: () => boolean;
  private bootBg = "#0d1015";

  constructor(private readonly options: WindowManagerOptions) {
    this.store = new WindowStateStore(options.stateFile);
    this.isDrainingFn = options.isDrainingOrTerminated ?? (() => false);
    if (options.userDataDir) this.bootBg = readThemeStyle(options.userDataDir).bg;
    this.toolPool = new ToolWindowPool(this.store, {
      pageUrl: options.pageUrl, icon: options.icon,
      prefs: () => this.prefs(),
      guardNavigation: (win) => this.guardNavigation(win),
      saveState: () => this.saveState(),
      broadcastEvent: (ch, payload, exclude) => this.broadcastEvent(ch, payload, exclude),
      isDestroying: () => this.isDrainingFn(),
    });
  }

  getApiAuth(): { apiBaseUrl: string; apiToken: string } { return { apiBaseUrl: this.options.apiBaseUrl, apiToken: this.options.token }; }
  getPageOrigin(): string { return this.options.pageUrl ? safeOrigin(this.options.pageUrl) : ""; }
  get mainWindow(): BrowserWindow | null { return this.main && !this.main.isDestroyed() ? this.main : null; }
  get tools(): Map<string, { window: BrowserWindow; url: string; onTop: boolean }> { return this.toolPool.entries; }
  private prefs(): Electron.WebPreferences { return { preload: this.options.preload, contextIsolation: true, nodeIntegration: false, sandbox: true }; }

  private guardNavigation(win: BrowserWindow): void {
    const allowedOrigin = safeOrigin(this.options.pageUrl);
    const handle = (event: Electron.Event, url: string): void => {
      const targetOrigin = safeOrigin(url);
      if (!targetOrigin) { event.preventDefault(); return; }
      if (allowedOrigin && targetOrigin === allowedOrigin) return;
      event.preventDefault();
      if (/^https?:\/\//i.test(url)) void shell.openExternal(url);
    };
    win.webContents.on("will-navigate", handle);
    win.webContents.on("will-redirect", handle);
  }

  private saveState(): void {
    this.store.scheduleSave(() => {
      const win = this.main;
      return !win || win.isDestroyed() ? null : { ...win.getBounds(), maximized: win.isMaximized(), onTop: win.isAlwaysOnTop() };
    });
  }

  private createMainShell(bg = this.bootBg): BrowserWindow {
    const rect = clampMainBounds(this.store.state, screen.getPrimaryDisplay().workArea);
    const win = new BrowserWindow({
      ...rect, minWidth: 1024, minHeight: 640, frame: false, resizable: true, show: false,
      backgroundColor: bg, ...(this.options.icon ? { icon: this.options.icon } : {}), webPreferences: this.prefs(),
    });
    for (const ev of ["resize", "move", "maximize", "unmaximize", "enter-full-screen", "leave-full-screen", "close"] as const) {
      win.on(ev as "resize", () => this.saveState());
    }
    win.webContents.setWindowOpenHandler(({ url }) => { if (/^https?:\/\//i.test(url)) void shell.openExternal(url); return { action: "deny" }; });
    if (this.store.state.onTop) win.setAlwaysOnTop(true);
    this.main = win;
    return win;
  }

  updateBackend(next: { apiBaseUrl: string; token: string }): void {
    this.options.apiBaseUrl = next.apiBaseUrl;
    this.options.token = next.token;
    const payload = { apiBaseUrl: next.apiBaseUrl, apiToken: next.token };
    for (const win of [this.main, ...this.toolPool.getAllWindows()]) {
      if (win && !win.isDestroyed()) win.webContents.send("backend_ready", payload);
    }
  }

  broadcastEvent(channel: string, payload: unknown, exclude?: Electron.WebContents): void {
    const msg = { channel, payload };
    for (const win of [this.main, ...this.toolPool.getAllWindows()]) {
      if (win && !win.isDestroyed() && win.webContents !== exclude) win.webContents.send("window_bus_event", msg);
    }
  }

  createMain(onShown?: () => void): BrowserWindow {
    const win = this.createMainShell(this.bootBg);
    win.once("ready-to-show", () => { if (this.store.state.maximized) win.maximize(); win.show(); onShown?.(); });
    this.guardNavigation(win);
    void win.loadURL(this.options.pageUrl);
    return win;
  }

  getTrayHibernateEnabled(): boolean { return this.store.state.trayHibernate !== false; }
  setTrayHibernateEnabled(enabled: boolean): void {
    this.store.state.trayHibernate = Boolean(enabled);
    this.store.flush(null);
    if (!enabled) this.cancelTrayHibernate();
  }
  private cancelTrayHibernate(): void {
    if (this.trayHibernateTimer) { clearTimeout(this.trayHibernateTimer); this.trayHibernateTimer = null; }
  }

  showMain(): void {
    this.cancelTrayHibernate();
    const w = this.mainWindow;
    if (w) { if (w.isMinimized()) w.restore(); w.show(); w.focus(); return; }
    if (!this.isDrainingFn()) this.createMain();
  }
  minimizeMain(): void { this.mainWindow?.minimize(); }
  hideMain(): void {
    this.mainWindow?.hide();
    this.cancelTrayHibernate();
    if (!this.getTrayHibernateEnabled() || this.isDrainingFn()) return;
    this.trayHibernateTimer = setTimeout(() => {
      this.trayHibernateTimer = null;
      const win = this.main;
      if (!win || win.isDestroyed() || win.isVisible() || this.isDrainingFn()) return;
      this.store.flush({ ...win.getBounds(), maximized: win.isMaximized(), onTop: win.isAlwaysOnTop() });
      win.destroy();
      this.main = null;
      this.options.onHibernate?.();
    }, this.options.trayHibernateDelayMs ?? 60_000);
  }
  toggleMaximize(): { ok: boolean; maximized: boolean } {
    const w = this.mainWindow;
    if (!w) return { ok: false, maximized: false };
    if (w.isMaximized()) w.unmaximize(); else w.maximize();
    return { ok: true, maximized: w.isMaximized() };
  }
  mainState(): { ok: boolean; maximized: boolean; on_top: boolean } {
    const w = this.mainWindow;
    return { ok: true, maximized: w?.isMaximized() ?? false, on_top: w?.isAlwaysOnTop() ?? false };
  }
  setMainOnTop(onTop: boolean): { ok: boolean; on_top: boolean } {
    const w = this.mainWindow;
    if (!w) return { ok: false, on_top: false };
    w.setAlwaysOnTop(Boolean(onTop));
    this.saveState();
    return { ok: true, on_top: w.isAlwaysOnTop() };
  }

  getOpenToolKeys(): string[] { return this.toolPool.getOpenToolKeys(); }
  openToolWindow(k: string, p: string, t: string, w = 760, h = 620, top = false, opt?: { showInactive?: boolean; useCursorDisplay?: boolean }): object {
    return this.toolPool.openToolWindow(k, p, t, w, h, top, opt);
  }
  toggleAppraisalWindow(text: string): void { this.toolPool.toggleAppraisalWindow(text); }
  setToolOnTop(k: string, top: boolean): object { return this.toolPool.setToolOnTop(k, top); }
  getToolOnTop(k: string): object { return this.toolPool.getToolOnTop(k); }
  closeToolWindow(k: string): object { return this.toolPool.closeToolWindow(k); }

  minimizeWindow(win: BrowserWindow | null): { ok: boolean } { if (!win || win.isDestroyed()) return { ok: false }; win.minimize(); return { ok: true }; }
  toggleMaximizeWindow(win: BrowserWindow | null): { ok: boolean; maximized: boolean } {
    if (!win || win.isDestroyed()) return { ok: false, maximized: false };
    if (win.isMaximized()) win.unmaximize(); else win.maximize();
    return { ok: true, maximized: win.isMaximized() };
  }
  getWindowState(win: BrowserWindow | null): { ok: boolean; maximized: boolean; on_top: boolean; title: string } {
    if (!win || win.isDestroyed()) return { ok: false, maximized: false, on_top: false, title: "" };
    return { ok: true, maximized: win.isMaximized(), on_top: win.isAlwaysOnTop(), title: win.getTitle() };
  }
  setWindowOnTop(win: BrowserWindow | null, onTop: boolean): { ok: boolean; on_top: boolean } {
    if (!win || win.isDestroyed()) return { ok: false, on_top: false };
    win.setAlwaysOnTop(Boolean(onTop));
    if (win === this.main) this.saveState(); else this.toolPool.setToolWindowOnTopByInstance(win, onTop);
    return { ok: true, on_top: win.isAlwaysOnTop() };
  }
  closeWindow(win: BrowserWindow | null, quitMain: () => void): { ok: boolean } {
    if (!win || win.isDestroyed()) return { ok: false };
    if (win === this.main) { quitMain(); return { ok: true }; }
    if (this.toolPool.closeToolWindowByInstance(win)) return { ok: true };
    win.close();
    return { ok: true };
  }

  prepareQuit(): void { /* draining 状态由 LifecycleCoordinator 统一维护 */ }
  destroyAll(): void {
    this.cancelTrayHibernate();
    const snap = this.main && !this.main.isDestroyed() ? { ...this.main.getBounds(), maximized: this.main.isMaximized(), onTop: this.main.isAlwaysOnTop() } : null;
    this.store.flush(snap);
    if (this.main && !this.main.isDestroyed()) this.main.destroy();
    this.toolPool.destroyAll();
    this.main = null;
  }
}
