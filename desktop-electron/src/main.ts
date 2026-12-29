import { app, clipboard, Menu, nativeImage, Tray } from "electron";
import fs from "node:fs";
import path from "node:path";
import { APP_URL, registerAppProtocol, registerAppScheme } from "./app-protocol";
import { showCrashDialogAndRecover } from "./crash-recovery";
import { HotkeyManager, readAppraisalHotkeySetting } from "./hotkeys";
import { registerIpcHandlers, unregisterIpcHandlers } from "./ipc-handlers";
import { Sidecar, type SidecarInfo } from "./sidecar";
import { WindowManager } from "./window-manager";

const isDev = process.argv.includes("--dev");
const DEV_WEB_URL = "http://127.0.0.1:5173";

if (!app.isPackaged) {
  const isolatedRoot = process.env.EVE_ASSISTANT_APP_ROOT?.trim();
  const devUserData = isolatedRoot
    ? path.join(path.resolve(isolatedRoot), ".electron-userData")
    : path.join(app.getPath("appData"), "eve-industrial-assistant-desktop-dev");
  app.setPath("userData", devUserData);
}

const hasLock = app.requestSingleInstanceLock();

if (!hasLock) {
  console.warn("[desktop] 检测到已有实例运行，正在唤起既有窗口并退出当前进程");
  app.quit();
} else {
  registerAppScheme();
  if (process.platform === "win32") {
    app.setAppUserModelId("com.eveindustrialassistant.desktop");
  }

  let manager: WindowManager | null = null;
  let sidecar: Sidecar | null = null;
  let tray: Tray | null = null;
  let trayBalloonShown = false;
  const hotkeys = new HotkeyManager();
  let quitting = false;
  let gracefulDone = false;

  const destroyTray = (): void => {
    if (tray) {
      try {
        tray.destroy();
      } catch {
        // ignore tray destroy errors during shutdown
      }
      tray = null;
    }
  };

  const quit = (): void => {
    if (quitting) return;
    quitting = true;
    manager?.prepareQuit();
    destroyTray();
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

  const buildManager = (info?: SidecarInfo): WindowManager => {
    return new WindowManager({
      pageUrl: isDev ? DEV_WEB_URL : APP_URL,
      apiBaseUrl: info?.url ?? "",
      token: info?.token ?? "",
      preload: preloadPath(),
      stateFile: stateFile(),
      userDataDir: app.getPath("userData"),
      icon: appIconPath() || undefined,
    });
  };

  const createTray = (): void => {
    if (tray) return;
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
    tray.on("click", () => manager?.showMain());
    tray.on("double-click", () => manager?.showMain());
  };

  const notifyHiddenToTray = (): void => {
    if (trayBalloonShown || !tray || process.platform !== "win32" || typeof tray.displayBalloon !== "function") {
      return;
    }
    trayBalloonShown = true;
    try {
      tray.displayBalloon({
        iconType: "info",
        title: "EVE Online 工业助手",
        content: "应用已最小化到系统托盘，点击托盘图标可重新打开，右键可退出。",
      });
    } catch {
      // ignore system notification policy errors
    }
  };

  const boot = async (): Promise<void> => {
    sidecar = new Sidecar({
      onRestart: (info) => {
        if (quitting) return;
        console.log(`[sidecar] 已重启，本地 API 端口 ${info.port}`);
        manager?.updateBackend({ apiBaseUrl: info.url, token: info.token });
      },
      onFatal: () => quit(),
    });
    const sidecarPromise = sidecar.start();
    await app.whenReady();
    if (!isDev) {
      const appDir = app.isPackaged ? path.join(process.resourcesPath, "backend", "app") : path.resolve(__dirname, "..", "..");
      registerAppProtocol(path.join(appDir, "web", "dist"), app.getPath("userData"), () => manager?.getApiAuth().apiBaseUrl ?? "", appDir);
    }
    manager = buildManager();
    registerIpcHandlers(manager, quit, hotkeys, notifyHiddenToTray);
    manager.createMain();
    hotkeys.registerAppraisal(readAppraisalHotkeySetting(app.getPath("userData")), () => {
      manager?.toggleAppraisalWindow(clipboard.readText());
    });
    let info: SidecarInfo;
    try {
      info = await sidecarPromise;
    } catch (error) {
      destroyTray();
      manager.destroyAll();
      await showCrashDialogAndRecover("启动失败", error instanceof Error ? error.message : String(error));
      quit();
      return;
    }
    if (quitting) return;
    createTray();
    manager.updateBackend({ apiBaseUrl: info.url, token: info.token });
  };

  app.on("second-instance", () => manager?.showMain());
  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") quit();
  });
  app.on("before-quit", (event) => {
    quitting = true;
    manager?.prepareQuit();
    destroyTray();
    if (sidecar?.running && !gracefulDone) {
      event.preventDefault();
      gracefulDone = true;
      manager?.hideMain();
      void sidecar.stopGraceful().finally(() => {
        manager?.destroyAll();
        app.quit();
      });
    }
  });
  app.on("will-quit", () => {
    quitting = true;
    hotkeys.unregisterAll();
    unregisterIpcHandlers();
    sidecar?.stop();
    manager?.destroyAll();
    destroyTray();
  });
  void boot().catch(async (error: unknown) => {
    await showCrashDialogAndRecover("Electron 桌面壳启动失败", error instanceof Error ? error.message : String(error));
    quit();
  });
}
