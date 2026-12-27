import { BrowserWindow, screen, shell } from "electron";
import fs from "node:fs";
import path from "node:path";

interface SavedState {
  width: number;
  height: number;
  x?: number;
  y?: number;
  maximized?: boolean;
  onTop?: boolean;
}

interface ToolEntry {
  window: BrowserWindow;
  url: string;
  onTop: boolean;
}

export interface WindowManagerOptions {
  pageUrl: string;
  apiBaseUrl: string;
  token: string;
  preload: string;
  stateFile: string;
}

export class WindowManager {
  private main: BrowserWindow | null = null;
  private readonly tools = new Map<string, ToolEntry>();
  private state: SavedState = { width: 1400, height: 800, maximized: false, onTop: false };
  private saveTimer: NodeJS.Timeout | null = null;

  constructor(private readonly options: WindowManagerOptions) {
    this.state = this.readState();
  }

  private readState(): SavedState {
    try {
      const raw = JSON.parse(fs.readFileSync(this.options.stateFile, "utf8")) as SavedState;
      if (Number.isFinite(raw.width) && Number.isFinite(raw.height)) return { ...this.state, ...raw };
    } catch {
      // 首次启动或文件损坏时使用默认尺寸。
    }
    return this.state;
  }

  private prefs(): Electron.WebPreferences {
    return {
      preload: this.options.preload,
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      additionalArguments: [
        `--eve-api-base=${this.options.apiBaseUrl}`,
        `--eve-api-token=${this.options.token}`,
      ],
    };
  }

  /**
   * 统一拦截窗口导航：仅放行与当前 pageUrl 同源的地址；外部 http/https 交给系统浏览器打开，
   * 其余协议或无法解析的地址直接阻止。无返回值，副作用为阻止导航或调用 shell.openExternal。
   */
  private guardNavigation(win: BrowserWindow): void {
    win.webContents.on("will-navigate", (event, url) => {
      let target: URL;
      try {
        target = new URL(url);
      } catch {
        event.preventDefault();
        return;
      }
      if (target.origin === new URL(this.options.pageUrl).origin) return;
      event.preventDefault();
      if (target.protocol === "http:" || target.protocol === "https:") void shell.openExternal(target.toString());
    });
  }

  private saveState(): void {
    if (this.saveTimer) clearTimeout(this.saveTimer);
    this.saveTimer = setTimeout(() => {
      const win = this.main;
      if (win && !win.isDestroyed()) {
        const bounds = win.getBounds();
        this.state = {
          ...this.state,
          ...bounds,
          maximized: win.isMaximized(),
          onTop: win.isAlwaysOnTop(),
        };
      }
      try {
        fs.mkdirSync(path.dirname(this.options.stateFile), { recursive: true });
        fs.writeFileSync(this.options.stateFile, JSON.stringify(this.state, null, 2), "utf8");
      } catch (error) {
        console.error("[window-state] 保存失败", error);
      }
    }, 200);
  }

  get mainWindow(): BrowserWindow | null {
    return this.main && !this.main.isDestroyed() ? this.main : null;
  }

  createMain(): BrowserWindow {
    const work = screen.getPrimaryDisplay().workArea;
    const width = Math.min(this.state.width, work.width);
    const height = Math.min(this.state.height, work.height);
    const clampedX = Math.min(Math.max(this.state.x ?? work.x + (work.width - width) / 2, work.x), work.x + work.width - width);
    const clampedY = Math.min(Math.max(this.state.y ?? work.y + (work.height - height) / 2, work.y), work.y + work.height - height);
    const win = new BrowserWindow({
      x: Math.round(clampedX),
      y: Math.round(clampedY),
      width,
      height,
      minWidth: 1024,
      minHeight: 640,
      frame: false,
      resizable: true,
      show: false,
      backgroundColor: "#0d1015",
      webPreferences: this.prefs(),
    });
    win.once("ready-to-show", () => win.show());
    win.on("resize", () => this.saveState());
    win.on("move", () => this.saveState());
    win.on("maximize", () => this.saveState());
    win.on("unmaximize", () => this.saveState());
    win.on("enter-full-screen", () => this.saveState());
    win.on("leave-full-screen", () => this.saveState());
    win.on("close", () => this.saveState());
    this.guardNavigation(win);
    win.webContents.setWindowOpenHandler(({ url }) => {
      if (/^https?:\/\//i.test(url)) void shell.openExternal(url);
      return { action: "deny" };
    });
    void win.loadURL(this.options.pageUrl);
    if (this.state.maximized) win.maximize();
    if (this.state.onTop) win.setAlwaysOnTop(true);
    this.main = win;
    return win;
  }

  showMain(): void {
    const win = this.mainWindow;
    if (!win) return;
    if (win.isMinimized()) win.restore();
    win.show();
    win.focus();
  }

  minimizeMain(): void {
    this.mainWindow?.minimize();
  }

  hideMain(): void {
    this.mainWindow?.hide();
  }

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

  openToolWindow(key: string, rawPath: string, title: string, width = 760, height = 620, onTop = false): object {
    if (!key) return { ok: false, error: "窗口 key 不能为空" };
    const base = new URL(this.options.pageUrl);
    const safePath = rawPath.startsWith("/") ? rawPath : `/${rawPath}`;
    const target = new URL(safePath, base);
    if (target.origin !== base.origin) return { ok: false, error: "禁止打开站外工具地址" };
    const url = target.toString();
    const existing = this.tools.get(key);
    if (existing && !existing.window.isDestroyed()) {
      if (existing.url !== url) {
        void existing.window.loadURL(url);
        existing.url = url;
      }
      existing.window.setTitle(title);
      existing.window.setAlwaysOnTop(Boolean(onTop));
      existing.onTop = Boolean(onTop);
      existing.window.show();
      existing.window.focus();
      return { ok: true, reused: true, key, on_top: existing.onTop };
    }
    const win = new BrowserWindow({
      width: Math.max(340, Number(width) || 760),
      height: Math.max(260, Number(height) || 620),
      minWidth: 340,
      minHeight: 260,
      title,
      resizable: true,
      show: false,
      alwaysOnTop: Boolean(onTop),
      backgroundColor: "#0d1015",
      webPreferences: this.prefs(),
    });
    const entry: ToolEntry = { window: win, url, onTop: Boolean(onTop) };
    this.tools.set(key, entry);
    win.once("ready-to-show", () => win.show());
    win.on("closed", () => {
      if (this.tools.get(key)?.window === win) this.tools.delete(key);
    });
    this.guardNavigation(win);
    win.webContents.setWindowOpenHandler(({ url: next }) => {
      if (/^https?:\/\//i.test(next)) void shell.openExternal(next);
      return { action: "deny" };
    });
    void win.loadURL(url);
    if (onTop) win.setAlwaysOnTop(true);
    return { ok: true, reused: false, key, on_top: Boolean(onTop) };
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
    if (entry && !entry.window.isDestroyed()) entry.window.destroy();
    return { ok: true, key };
  }

  destroyAll(): void {
    if (this.saveTimer) clearTimeout(this.saveTimer);
    if (this.main && !this.main.isDestroyed()) {
      const bounds = this.main.getBounds();
      this.state = { ...this.state, ...bounds, maximized: this.main.isMaximized(), onTop: this.main.isAlwaysOnTop() };
      try {
        fs.mkdirSync(path.dirname(this.options.stateFile), { recursive: true });
        fs.writeFileSync(this.options.stateFile, JSON.stringify(this.state, null, 2), "utf8");
      } catch {
        // 退出期持久化失败不阻塞进程清理。
      }
      this.main.destroy();
    }
    for (const entry of this.tools.values()) if (!entry.window.isDestroyed()) entry.window.destroy();
    this.tools.clear();
    this.main = null;
  }
}
