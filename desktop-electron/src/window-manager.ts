import { BrowserWindow, screen, shell } from "electron";
import { readThemeStyle, safeOrigin } from "./app-protocol";
import { WindowStateStore, clampMainBounds, resolveToolBounds } from "./window-state";

interface ToolEntry { window: BrowserWindow; url: string; onTop: boolean; }
export interface WindowManagerOptions {
  pageUrl: string; apiBaseUrl: string; token: string; preload: string; stateFile: string;
  userDataDir?: string; icon?: string;
}

const REUSABLE_TOOL_KEYS = new Set([
  "procurement",
  "launcher",
  "trade-cart",
  "manufacturable",
  "ai-assistant",
  "appraisal",
]);

export class WindowManager {
  private main: BrowserWindow | null = null;
  private readonly tools = new Map<string, ToolEntry>();
  private lastAppraisalClip = "";
  private readonly store: WindowStateStore;
  private destroying = false;
  private bootBg = "#0d1015";

  constructor(private readonly options: WindowManagerOptions) {
    this.store = new WindowStateStore(options.stateFile);
    if (options.userDataDir) this.bootBg = readThemeStyle(options.userDataDir).bg;
  }

  getApiAuth(): { apiBaseUrl: string; apiToken: string } {
    return { apiBaseUrl: this.options.apiBaseUrl, apiToken: this.options.token };
  }

  getPageOrigin(): string {
    return this.options.pageUrl ? safeOrigin(this.options.pageUrl) : "";
  }

  private prefs(): Electron.WebPreferences {
    return { preload: this.options.preload, contextIsolation: true, nodeIntegration: false, sandbox: true };
  }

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
      if (!win || win.isDestroyed()) return null;
      return { ...win.getBounds(), maximized: win.isMaximized(), onTop: win.isAlwaysOnTop() };
    });
  }

  get mainWindow(): BrowserWindow | null {
    return this.main && !this.main.isDestroyed() ? this.main : null;
  }

  private createMainShell(bg = this.bootBg): BrowserWindow {
    const rect = clampMainBounds(this.store.state, screen.getPrimaryDisplay().workArea);
    const win = new BrowserWindow({
      ...rect, minWidth: 1024, minHeight: 640,
      frame: false, resizable: true, show: false, backgroundColor: bg,
      ...(this.options.icon ? { icon: this.options.icon } : {}), webPreferences: this.prefs(),
    });
    for (const ev of ["resize", "move", "maximize", "unmaximize", "enter-full-screen", "leave-full-screen", "close"] as const) {
      win.on(ev as "resize", () => this.saveState());
    }
    win.webContents.setWindowOpenHandler(({ url }) => {
      if (/^https?:\/\//i.test(url)) void shell.openExternal(url);
      return { action: "deny" };
    });
    if (this.store.state.onTop) win.setAlwaysOnTop(true);
    this.main = win;
    return win;
  }

  updateBackend(next: { apiBaseUrl: string; token: string }): void {
    this.options.apiBaseUrl = next.apiBaseUrl;
    this.options.token = next.token;
    const payload = { apiBaseUrl: next.apiBaseUrl, apiToken: next.token };
    for (const win of [this.main, ...Array.from(this.tools.values(), (e) => e.window)]) {
      if (win && !win.isDestroyed()) win.webContents.send("backend_ready", payload);
    }
  }

  broadcastEvent(channel: string, payload: unknown, exclude?: Electron.WebContents): void {
    const msg = { channel, payload };
    for (const win of [this.main, ...Array.from(this.tools.values(), (e) => e.window)]) {
      if (win && !win.isDestroyed() && win.webContents !== exclude) win.webContents.send("window_bus_event", msg);
    }
  }

  getOpenToolKeys(): string[] {
    const keys: string[] = [];
    for (const [k, e] of this.tools.entries()) if (!e.window.isDestroyed() && e.window.isVisible()) keys.push(k);
    return keys;
  }

  createMain(onShown?: () => void): BrowserWindow {
    const win = this.createMainShell(this.bootBg);
    win.once("ready-to-show", () => {
      if (this.store.state.maximized) win.maximize();
      win.show();
      onShown?.();
    });
    this.guardNavigation(win);
    void win.loadURL(this.options.pageUrl);
    return win;
  }

  showMain(): void {
    const win = this.mainWindow;
    if (!win) return;
    if (win.isMinimized()) win.restore();
    win.show();
    win.focus();
  }

  minimizeMain(): void { this.mainWindow?.minimize(); }
  hideMain(): void { this.mainWindow?.hide(); }

  toggleMaximize(): { ok: boolean; maximized: boolean } {
    const win = this.mainWindow;
    if (!win) return { ok: false, maximized: false };
    if (win.isMaximized()) win.unmaximize();
    else win.maximize();
    return { ok: true, maximized: win.isMaximized() };
  }

  mainState(): { ok: boolean; maximized: boolean; on_top: boolean } {
    const win = this.mainWindow;
    return { ok: true, maximized: win?.isMaximized() ?? false, on_top: win?.isAlwaysOnTop() ?? false };
  }

  setMainOnTop(onTop: boolean): { ok: boolean; on_top: boolean } {
    const win = this.mainWindow;
    if (!win) return { ok: false, on_top: false };
    win.setAlwaysOnTop(Boolean(onTop));
    this.saveState();
    return { ok: true, on_top: win.isAlwaysOnTop() };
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
    const base = new URL(this.options.pageUrl);
    const safePath = rawPath.startsWith("/") ? rawPath : `/${rawPath}`;
    const target = new URL(safePath, base);
    if (safeOrigin(target.toString()) !== safeOrigin(base.toString())) return { ok: false, error: "禁止打开站外工具地址" };
    const url = target.toString();
    const applyOnTop = (win: BrowserWindow, top: boolean): void => {
      if (top && key === "appraisal") win.setAlwaysOnTop(true, "screen-saver");
      else win.setAlwaysOnTop(Boolean(top));
    };
    const showWin = (win: BrowserWindow): void => {
      if (options?.showInactive) {
        win.showInactive();
      } else {
        win.show();
        win.focus();
      }
    };
    const existing = this.tools.get(key);
    if (existing && !existing.window.isDestroyed()) {
      if (existing.url !== url) {
        void existing.window.loadURL(url);
        existing.url = url;
      }
      if (existing.window.isMinimized()) existing.window.restore();
      existing.window.setTitle(title);
      applyOnTop(existing.window, Boolean(onTop));
      existing.onTop = Boolean(onTop);
      showWin(existing.window);
      return { ok: true, reused: true, key, on_top: existing.onTop };
    }
    const savedTool = this.store.getToolState(key);
    const useCursor = Boolean(options?.useCursorDisplay);
    const useSavedDisplay = !useCursor && Boolean(savedTool && Number.isFinite(savedTool.x) && Number.isFinite(savedTool.y));
    const display = useSavedDisplay
      ? screen.getDisplayNearestPoint({ x: savedTool!.x!, y: savedTool!.y! })
      : screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
    const bounds = resolveToolBounds(savedTool, width, height, display.workArea, useCursor);
    const initOnTop = typeof savedTool?.onTop === "boolean" ? savedTool.onTop : Boolean(onTop);
    const win = new BrowserWindow({
      ...bounds, minWidth: 340, minHeight: 260, title, frame: false,
      autoHideMenuBar: true, resizable: true, show: false, alwaysOnTop: initOnTop, backgroundColor: "#0d1015",
      ...(this.options.icon ? { icon: this.options.icon } : {}), webPreferences: this.prefs(),
    });
    win.setMenuBarVisibility(false);
    this.tools.set(key, { window: win, url, onTop: initOnTop });
    const saveToolBounds = () => {
      if (win.isDestroyed()) return;
      this.store.updateToolBounds(key, win.getBounds(), win.isAlwaysOnTop());
      this.saveState();
    };
    const isReusable = REUSABLE_TOOL_KEYS.has(key);
    win.once("ready-to-show", () => showWin(win));
    win.on("show", () => this.broadcastEvent("tool_window_state", { key, open: true }));
    win.on("hide", () => this.broadcastEvent("tool_window_state", { key, open: false }));
    win.on("resize", saveToolBounds);
    win.on("move", saveToolBounds);
    win.on("close", (event) => {
      saveToolBounds();
      if (isReusable && !this.destroying) { event.preventDefault(); win.hide(); }
    });
    win.on("closed", () => {
      if (this.tools.get(key)?.window === win) this.tools.delete(key);
      this.broadcastEvent("tool_window_state", { key, open: false });
    });
    this.guardNavigation(win);
    win.webContents.setWindowOpenHandler(({ url: next }) => {
      if (/^https?:\/\//i.test(next)) void shell.openExternal(next);
      return { action: "deny" };
    });
    void win.loadURL(url);
    if (initOnTop) applyOnTop(win, true);
    return { ok: true, reused: false, key, on_top: initOnTop };
  }

  /** 热键呼出/切换无抢焦置顶估价窗；可见且剪贴板未变时自动隐藏。 */
  toggleAppraisalWindow(clipboardText: string): void {
    const existing = this.tools.get("appraisal");
    const visible = Boolean(existing && !existing.window.isDestroyed() && existing.window.isVisible());
    if (visible && clipboardText === this.lastAppraisalClip) {
      existing!.window.hide();
      return;
    }
    this.lastAppraisalClip = clipboardText;
    this.openToolWindow("appraisal", "/window/appraisal", "快捷估价", 460, 520, true, {
      showInactive: true,
      useCursorDisplay: !visible,
    });
    this.broadcastEvent("appraisal_clipboard", { text: clipboardText, ts: Date.now() });
  }

  minimizeWindow(win: BrowserWindow | null): { ok: boolean } {
    if (!win || win.isDestroyed()) return { ok: false };
    win.minimize();
    return { ok: true };
  }

  toggleMaximizeWindow(win: BrowserWindow | null): { ok: boolean; maximized: boolean } {
    if (!win || win.isDestroyed()) return { ok: false, maximized: false };
    if (win.isMaximized()) win.unmaximize();
    else win.maximize();
    return { ok: true, maximized: win.isMaximized() };
  }

  getWindowState(win: BrowserWindow | null): { ok: boolean; maximized: boolean; on_top: boolean; title: string } {
    if (!win || win.isDestroyed()) return { ok: false, maximized: false, on_top: false, title: "" };
    return { ok: true, maximized: win.isMaximized(), on_top: win.isAlwaysOnTop(), title: win.getTitle() };
  }

  setWindowOnTop(win: BrowserWindow | null, onTop: boolean): { ok: boolean; on_top: boolean } {
    if (!win || win.isDestroyed()) return { ok: false, on_top: false };
    win.setAlwaysOnTop(Boolean(onTop));
    if (win === this.main) {
      this.saveState();
    } else {
      for (const [k, entry] of this.tools.entries()) {
        if (entry.window === win) {
          entry.onTop = Boolean(onTop);
          const prev = this.store.getToolState(k);
          const b = prev && Number.isFinite(prev.width) && Number.isFinite(prev.height)
            ? { x: prev.x ?? 0, y: prev.y ?? 0, width: prev.width, height: prev.height }
            : win.getBounds();
          this.store.updateToolBounds(k, b, entry.onTop);
          this.saveState();
        }
      }
    }
    return { ok: true, on_top: win.isAlwaysOnTop() };
  }

  closeWindow(win: BrowserWindow | null, quitMain: () => void): { ok: boolean } {
    if (!win || win.isDestroyed()) return { ok: false };
    if (win === this.main) { quitMain(); return { ok: true }; }
    for (const [k, entry] of this.tools.entries()) {
      if (entry.window === win) {
        if (REUSABLE_TOOL_KEYS.has(k) && !this.destroying) { win.hide(); return { ok: true }; }
        this.tools.delete(k);
        break;
      }
    }
    win.close();
    return { ok: true };
  }

  setToolOnTop(key: string, onTop: boolean): object {
    const entry = this.tools.get(key);
    if (!entry || entry.window.isDestroyed()) return { ok: false, key, on_top: false };
    entry.window.setAlwaysOnTop(Boolean(onTop));
    entry.onTop = Boolean(onTop);
    return { ok: true, key, on_top: entry.onTop };
  }

  getToolOnTop(key: string): object {
    const entry = this.tools.get(key);
    return { ok: true, key, on_top: Boolean(entry && !entry.window.isDestroyed() && entry.window.isAlwaysOnTop()) };
  }

  closeToolWindow(key: string): object {
    const entry = this.tools.get(key);
    this.tools.delete(key);
    this.broadcastEvent("tool_window_state", { key, open: false });
    if (entry && !entry.window.isDestroyed()) entry.window.destroy();
    return { ok: true, key };
  }

  prepareQuit(): void {
    this.destroying = true;
  }

  destroyAll(): void {
    this.destroying = true;
    const snap = this.main && !this.main.isDestroyed()
      ? { ...this.main.getBounds(), maximized: this.main.isMaximized(), onTop: this.main.isAlwaysOnTop() }
      : null;
    this.store.flush(snap);
    if (this.main && !this.main.isDestroyed()) this.main.destroy();
    for (const entry of this.tools.values()) if (!entry.window.isDestroyed()) entry.window.destroy();
    this.tools.clear();
    this.main = null;
  }
}
