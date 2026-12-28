import { BrowserWindow, screen, shell } from "electron";
import fs from "node:fs";
import path from "node:path";

interface SavedToolWindowState {
  width: number;
  height: number;
  x?: number;
  y?: number;
  onTop?: boolean;
}

interface SavedState {
  width: number;
  height: number;
  x?: number;
  y?: number;
  maximized?: boolean;
  onTop?: boolean;
  toolWindows?: Record<string, SavedToolWindowState>;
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
  icon?: string;
}

const REUSABLE_TOOL_KEYS = new Set([
  "procurement",
  "launcher",
  "trade-cart",
  "manufacturable",
  "ai-assistant",
]);

export class WindowManager {
  private main: BrowserWindow | null = null;
  private readonly tools = new Map<string, ToolEntry>();
  private state: SavedState = { width: 1400, height: 800, maximized: false, onTop: false };
  private saveTimer: NodeJS.Timeout | null = null;
  private destroying = false;
  private bootBg = "#0d1015";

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

  getApiAuth(): { apiBaseUrl: string; apiToken: string } {
    return { apiBaseUrl: this.options.apiBaseUrl, apiToken: this.options.token };
  }

  private prefs(): Electron.WebPreferences {
    return {
      preload: this.options.preload,
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    };
  }

  /**
   * 统一拦截窗口导航与重定向：仅放行与当前 pageUrl 同源的地址；外部 http/https 交给系统浏览器打开，
   * 其余协议或无法解析的地址直接阻止。
   */
  private guardNavigation(win: BrowserWindow): void {
    const allowedOrigin = new URL(this.options.pageUrl).origin;
    const handle = (event: Electron.Event, url: string): void => {
      let target: URL;
      try {
        target = new URL(url);
      } catch {
        event.preventDefault();
        return;
      }
      if (target.origin === allowedOrigin) return;
      event.preventDefault();
      if (target.protocol === "http:" || target.protocol === "https:") void shell.openExternal(target.toString());
    };
    win.webContents.on("will-navigate", handle);
    win.webContents.on("will-redirect", handle);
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

  private createMainShell(bg = this.bootBg): BrowserWindow {
    const work = screen.getPrimaryDisplay().workArea;
    const width = Math.min(this.state.width, work.width);
    const height = Math.min(this.state.height, work.height);
    const x = Math.min(Math.max(this.state.x ?? work.x + (work.width - width) / 2, work.x), work.x + work.width - width);
    const y = Math.min(Math.max(this.state.y ?? work.y + (work.height - height) / 2, work.y), work.y + work.height - height);
    const win = new BrowserWindow({
      x: Math.round(x), y: Math.round(y), width, height, minWidth: 1024, minHeight: 640,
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
    if (this.state.onTop) win.setAlwaysOnTop(true);
    this.main = win;
    return win;
  }

  /** 启动前按持久化主题打开唯一主窗口并展示轻量启动页，避免独立小弹窗与双加载界面。 */
  createBootWindow(userDataDir: string): BrowserWindow {
    let light = false;
    let accent = "orange";
    const candidates = [
      process.env.EVE_ASSISTANT_APP_ROOT ? path.join(process.env.EVE_ASSISTANT_APP_ROOT, "data", "settings.json") : "",
      path.join(userDataDir, "data", "settings.json"),
      path.resolve(__dirname, "..", "..", "data", "settings.json"),
      path.join(userDataDir, "settings.json"),
    ].filter(Boolean);
    const settingsPath = candidates.find((p) => fs.existsSync(p));
    if (settingsPath) {
      try {
        const s = JSON.parse(fs.readFileSync(settingsPath, "utf8")) as { theme?: string; rhine?: { accent?: string } };
        light = String(s.theme ?? "").includes("light");
        accent = String(s.rhine?.accent ?? "orange");
      } catch { /* 读取失败时回退默认暗色 */ }
    }
    const bg = (this.bootBg = light ? "#f3f0e8" : "#0d1015");
    const fg = light ? "#26282e" : "#e6edf3";
    const muted = light ? "#6c7079" : "#8b949e";
    const primary = accent === "green" ? "#16a34a" : accent === "blue" ? "#2563eb" : accent === "crimson" ? "#dc2626" : "#ff6b2b";
    const win = this.createMainShell(bg);
    win.once("ready-to-show", () => {
      if (this.state.maximized) win.maximize();
      win.show();
    });
    const html = `<!doctype html><meta charset="utf-8"><style>html,body{margin:0;height:100%;background:${bg};color:${fg};font:13px/1.5 'Microsoft YaHei UI',system-ui,sans-serif;user-select:none;-webkit-app-region:drag}.s{height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px}.b{width:180px;height:2px;background:rgba(128,128,128,.22);overflow:hidden;border-radius:1px}.b>span{display:block;width:40%;height:100%;background:${primary};animation:l 1.1s ease-in-out infinite}.t{font-size:11px;color:${muted};letter-spacing:.08em}@keyframes l{0%{transform:translateX(-100%)}100%{transform:translateX(350%)}}</style><div class="s"><div style="font-weight:700;letter-spacing:.06em">EVE Online 工业助手</div><div class="b"><span></span></div><div id="boot-sub" class="t">正在启动本地数据引擎…</div></div>`;
    void win.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(html)}`);
    return win;
  }

  /** 在启动阶段安全更新主窗口启动页状态文案。 */
  setBootStatus(text: string): void {
    const win = this.mainWindow;
    if (!win) return;
    void win.webContents.executeJavaScript(`var el=document.getElementById('boot-sub');if(el)el.textContent=${JSON.stringify(text)};`).catch(() => undefined);
  }

  /** Sidecar 就绪后注入鉴权配置并在同一主窗口无缝切换至工作台。 */
  attachBackend(next: { pageUrl: string; apiBaseUrl: string; token: string }): BrowserWindow {
    this.options.pageUrl = next.pageUrl;
    this.options.apiBaseUrl = next.apiBaseUrl;
    this.options.token = next.token;
    const win = this.mainWindow;
    if (!win) return this.createMain();
    this.guardNavigation(win);
    void win.loadURL(this.options.pageUrl);
    return win;
  }

  createMain(onShown?: () => void): BrowserWindow {
    const win = this.createMainShell(this.bootBg);
    win.once("ready-to-show", () => {
      if (this.state.maximized) win.maximize();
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
      if (existing.window.isMinimized()) existing.window.restore();
      existing.window.setTitle(title);
      existing.window.setAlwaysOnTop(Boolean(onTop));
      existing.onTop = Boolean(onTop);
      existing.window.show();
      existing.window.focus();
      return { ok: true, reused: true, key, on_top: existing.onTop };
    }
    const savedTool = this.state.toolWindows?.[key];
    const reqWidth = Math.max(340, Number(savedTool?.width ?? width) || 760);
    const reqHeight = Math.max(260, Number(savedTool?.height ?? height) || 620);
    const work = screen.getPrimaryDisplay().workArea;
    const initWidth = Math.min(reqWidth, work.width);
    const initHeight = Math.min(reqHeight, work.height);
    const initOnTop = typeof savedTool?.onTop === "boolean" ? savedTool.onTop : Boolean(onTop);
    const posOpts: Partial<Electron.BrowserWindowConstructorOptions> = {};
    if (savedTool && Number.isFinite(savedTool.x) && Number.isFinite(savedTool.y)) {
      const display = screen.getDisplayNearestPoint({ x: savedTool.x!, y: savedTool.y! });
      const area = display.workArea;
      posOpts.x = Math.round(Math.min(Math.max(savedTool.x!, area.x), area.x + area.width - initWidth));
      posOpts.y = Math.round(Math.min(Math.max(savedTool.y!, area.y), area.y + area.height - initHeight));
    }
    const win = new BrowserWindow({
      ...posOpts,
      width: initWidth,
      height: initHeight,
      minWidth: 340,
      minHeight: 260,
      title,
      frame: false,
      autoHideMenuBar: true,
      resizable: true,
      show: false,
      alwaysOnTop: initOnTop,
      backgroundColor: "#0d1015",
      ...(this.options.icon ? { icon: this.options.icon } : {}),
      webPreferences: this.prefs(),
    });
    win.setMenuBarVisibility(false);
    const entry: ToolEntry = { window: win, url, onTop: initOnTop };
    this.tools.set(key, entry);
    const saveToolBounds = () => {
      if (win.isDestroyed()) return;
      const bounds = win.getBounds();
      this.state.toolWindows = {
        ...(this.state.toolWindows ?? {}),
        [key]: { ...bounds, onTop: win.isAlwaysOnTop() },
      };
      this.saveState();
    };
    const isReusable = REUSABLE_TOOL_KEYS.has(key);
    win.once("ready-to-show", () => win.show());
    win.on("resize", saveToolBounds);
    win.on("move", saveToolBounds);
    win.on("close", (event) => {
      saveToolBounds();
      if (isReusable && !this.destroying) {
        event.preventDefault();
        win.hide();
      }
    });
    win.on("closed", () => {
      if (this.tools.get(key)?.window === win) this.tools.delete(key);
    });
    this.guardNavigation(win);
    win.webContents.setWindowOpenHandler(({ url: next }) => {
      if (/^https?:\/\//i.test(next)) void shell.openExternal(next);
      return { action: "deny" };
    });
    void win.loadURL(url);
    if (initOnTop) win.setAlwaysOnTop(true);
    return { ok: true, reused: false, key, on_top: initOnTop };
  }

  /** 按发起 IPC 的窗口实例最小化（主窗口或独立工具窗通用）。 */
  minimizeWindow(win: BrowserWindow | null): { ok: boolean } {
    if (!win || win.isDestroyed()) return { ok: false };
    win.minimize();
    return { ok: true };
  }

  /** 按发起 IPC 的窗口实例切换最大化/还原。 */
  toggleMaximizeWindow(win: BrowserWindow | null): { ok: boolean; maximized: boolean } {
    if (!win || win.isDestroyed()) return { ok: false, maximized: false };
    if (win.isMaximized()) win.unmaximize();
    else win.maximize();
    return { ok: true, maximized: win.isMaximized() };
  }

  /** 查询指定窗口实例的最大化、置顶状态与标题。 */
  getWindowState(win: BrowserWindow | null): { ok: boolean; maximized: boolean; on_top: boolean; title: string } {
    if (!win || win.isDestroyed()) return { ok: false, maximized: false, on_top: false, title: "" };
    return {
      ok: true,
      maximized: win.isMaximized(),
      on_top: win.isAlwaysOnTop(),
      title: win.getTitle(),
    };
  }

  /** 设置指定窗口实例置顶状态，并同步更新内部记录。 */
  setWindowOnTop(win: BrowserWindow | null, onTop: boolean): { ok: boolean; on_top: boolean } {
    if (!win || win.isDestroyed()) return { ok: false, on_top: false };
    win.setAlwaysOnTop(Boolean(onTop));
    if (win === this.main) {
      this.saveState();
    } else {
      for (const [k, entry] of this.tools.entries()) {
        if (entry.window === win) {
          entry.onTop = Boolean(onTop);
          this.state.toolWindows = {
            ...(this.state.toolWindows ?? {}),
            [k]: { ...(this.state.toolWindows?.[k] ?? win.getBounds()), onTop: entry.onTop },
          };
          this.saveState();
        }
      }
    }
    return { ok: true, on_top: win.isAlwaysOnTop() };
  }

  /** 关闭指定窗口：主窗口走退出回调，工具窗直接销毁并从 map 清理。 */
  closeWindow(win: BrowserWindow | null, quitMain: () => void): { ok: boolean } {
    if (!win || win.isDestroyed()) return { ok: false };
    if (win === this.main) {
      quitMain();
      return { ok: true };
    }
    for (const [k, entry] of this.tools.entries()) {
      if (entry.window === win) {
        if (REUSABLE_TOOL_KEYS.has(k) && !this.destroying) {
          win.hide();
          return { ok: true };
        }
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
    if (entry && !entry.window.isDestroyed()) entry.window.destroy();
    return { ok: true, key };
  }

  destroyAll(): void {
    this.destroying = true;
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
