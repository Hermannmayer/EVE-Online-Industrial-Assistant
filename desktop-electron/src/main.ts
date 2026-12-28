import { app, BrowserWindow, dialog, Menu, nativeImage, Tray } from "electron";
import fs from "node:fs";
import path from "node:path";
import { registerIpcHandlers, unregisterIpcHandlers } from "./ipc-handlers";
import { Sidecar, type SidecarInfo } from "./sidecar";
import { WindowManager } from "./window-manager";

const hasLock = app.requestSingleInstanceLock();
const isDev = process.argv.includes("--dev");
const DEV_WEB_URL = "http://127.0.0.1:5173";

if (!hasLock) {
  app.quit();
} else {
  if (process.platform === "win32") {
    app.setAppUserModelId("com.eveindustrialassistant.desktop");
  }

  let manager: WindowManager | null = null;
  let sidecar: Sidecar | null = null;
  let tray: Tray | null = null;
  let quitting = false;

  const quit = (): void => {
    if (quitting) return;
    quitting = true;
    app.quit();
  };

  const preloadPath = (): string => path.join(__dirname, "preload.js");
  const stateFile = (): string => path.join(app.getPath("userData"), "window-state.json");

  const appIconPath = (): string => {
    const candidates = app.isPackaged
      ? [path.join(process.resourcesPath, "icon.ico"), path.join(process.resourcesPath, "backend", "app", "web", "public", "assets", "app.ico")]
      : [path.resolve(__dirname, "..", "..", "web", "public", "assets", "app.ico")];
    return candidates.find((candidate) => fs.existsSync(candidate)) ?? "";
  };

  const buildManager = (info: SidecarInfo): WindowManager => {
    return new WindowManager({
      pageUrl: isDev ? DEV_WEB_URL : info.url,
      apiBaseUrl: info.url,
      token: info.token,
      preload: preloadPath(),
      stateFile: stateFile(),
      icon: appIconPath() || undefined,
    });
  };

  const createTray = (): void => {
    const iconPath = appIconPath();
    if (!iconPath) return;
    const image = nativeImage.createFromPath(iconPath);
    const icon = process.platform === "win32" ? image.resize({ width: 16, height: 16 }) : image;
    tray = new Tray(icon);
    tray.setToolTip("EVE Online 工业助手");
    tray.setContextMenu(
      Menu.buildFromTemplate([
        { label: "打开主窗口", click: () => manager?.showMain() },
        { type: "separator" },
        { label: "退出", click: () => quit() },
      ])
    );
    tray.on("double-click", () => manager?.showMain());
  };

  const createSplash = (): BrowserWindow => {
    const win = new BrowserWindow({
      width: 360,
      height: 140,
      frame: false,
      resizable: false,
      center: true,
      show: true,
      backgroundColor: "#0c1118",
      icon: appIconPath() || undefined,
      webPreferences: { contextIsolation: true, nodeIntegration: false },
    });
    const html = encodeURIComponent(
      '<!doctype html><meta charset="utf-8"><style>body{margin:0;height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;background:#0c1118;color:#e6edf3;font:14px/1.6 system-ui,sans-serif;user-select:none}small{color:#8b949e;margin-top:6px}</style><div>EVE Online 工业助手</div><small>正在启动本地数据引擎…</small>'
    );
    void win.loadURL(`data:text/html;charset=utf-8,${html}`);
    return win;
  };

  const boot = async (): Promise<void> => {
    await app.whenReady();
    const splash = createSplash();
    sidecar = new Sidecar({
      onRestart: (info) => {
        if (quitting) return;
        console.log(`[sidecar] 已重启，本地 API 端口 ${info.port}`);
        unregisterIpcHandlers();
        manager?.destroyAll();
        manager = buildManager(info);
        registerIpcHandlers(manager, quit);
        manager.createMain();
      },
      onFatal: () => quit(),
    });
    let info: SidecarInfo;
    try {
      info = await sidecar.start();
    } catch (error) {
      if (!splash.isDestroyed()) splash.close();
      dialog.showErrorBox("启动失败", error instanceof Error ? error.message : String(error));
      quit();
      return;
    }
    manager = buildManager(info);
    registerIpcHandlers(manager, quit);
    createTray();
    let splashClosed = false;
    const closeSplash = (): void => {
      if (splashClosed) return;
      splashClosed = true;
      clearTimeout(splashFallback);
      if (!splash.isDestroyed()) splash.close();
    };
    const splashFallback = setTimeout(closeSplash, 8000);
    splashFallback.unref?.();
    manager.createMain(closeSplash);
  };

  app.on("second-instance", () => manager?.showMain());
  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") quit();
  });
  app.on("will-quit", () => {
    quitting = true;
    unregisterIpcHandlers();
    sidecar?.stop();
    manager?.destroyAll();
    tray?.destroy();
    tray = null;
  });
  void boot().catch((error: unknown) => {
    dialog.showErrorBox("Electron 桌面壳启动失败", error instanceof Error ? error.message : String(error));
    quit();
  });
}
