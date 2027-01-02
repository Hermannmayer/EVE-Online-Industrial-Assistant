/** Electron 桌面壳主进程入口：通过 LifecycleCoordinator 统一仲裁启动、托盘、恢复与退出。 */

import { app, clipboard, Menu, nativeImage, Tray } from "electron";
import fs from "node:fs";
import path from "node:path";
import { APP_URL, registerAppProtocol, registerAppScheme } from "./app-protocol";
import { showCrashDialogAndRecover } from "./crash-recovery";
import { HotkeyManager, readAppraisalHotkeySetting } from "./hotkeys";
import { registerIpcHandlers, unregisterIpcHandlers } from "./ipc-handlers";
import { LifecycleCoordinator } from "./lifecycle-coordinator";
import { Sidecar, type SidecarInfo } from "./sidecar";
import { WindowManager } from "./window-manager";

const isDev = process.argv.includes("--dev");
const DEV_WEB_URL = "http://127.0.0.1:5173";

if (!app.isPackaged) {
  const isolatedRoot = process.env.EVE_ASSISTANT_APP_ROOT?.trim();
  app.setPath("userData", isolatedRoot ? path.join(path.resolve(isolatedRoot), ".electron-userData") : path.join(app.getPath("appData"), "eve-industrial-assistant-desktop-dev"));
}

if (!app.requestSingleInstanceLock()) {
  console.warn("[desktop] 检测到已有实例运行，正在唤起既有窗口并退出当前进程");
  app.quit();
} else {
  registerAppScheme();
  if (process.platform === "win32") app.setAppUserModelId("com.eveindustrialassistant.desktop");

  let manager: WindowManager | null = null;
  let sidecar: Sidecar | null = null;
  let tray: Tray | null = null;
  let trayBalloonShown = false;
  const hotkeys = new HotkeyManager();

  const destroyTray = (): void => {
    if (!tray) return;
    try { tray.destroy(); } catch { /* ignore shutdown errors */ }
    tray = null;
  };

  const lifecycle = new LifecycleCoordinator({
    prepareQuit: () => manager?.prepareQuit(),
    hideMain: () => manager?.hideMain(),
    destroyAll: () => manager?.destroyAll(),
    destroyTray,
    unregisterHotkeys: () => hotkeys.unregisterAll(),
    unregisterIpc: () => unregisterIpcHandlers(),
    isSidecarRunning: () => Boolean(sidecar?.running),
    stopSidecarGraceful: () => (sidecar ? sidecar.stopGraceful() : Promise.resolve()),
    stopSidecarForce: () => sidecar?.stop(),
    quitApp: () => app.quit(),
  });

  const appIconPath = (): string => {
    const candidates = app.isPackaged
      ? [path.join(process.resourcesPath, "icon.ico"), path.join(process.resourcesPath, "backend", "app", "web", "public", "assets", "app.ico")]
      : [path.resolve(__dirname, "..", "..", "web", "public", "assets", "app.ico")];
    return candidates.find((c) => fs.existsSync(c)) ?? "";
  };

  const buildManager = (info?: SidecarInfo): WindowManager => new WindowManager({
    pageUrl: isDev ? DEV_WEB_URL : APP_URL, apiBaseUrl: info?.url ?? "", token: info?.token ?? "",
    preload: path.join(__dirname, "preload.js"), stateFile: path.join(app.getPath("userData"), "window-state.json"),
    userDataDir: app.getPath("userData"), icon: appIconPath() || undefined,
    isDrainingOrTerminated: () => lifecycle.isDrainingOrTerminated(),
    onHibernate: () => {
      const auth = manager?.getApiAuth();
      if (!auth?.apiBaseUrl) return;
      void fetch(`${auth.apiBaseUrl}/api/system/release-memory`, {
        method: "POST", headers: auth.apiToken ? { "X-App-Token": auth.apiToken } : undefined, signal: AbortSignal.timeout(3000),
      }).catch(() => {});
    },
  });

  const showMainAndMarkReady = (): void => { lifecycle.markRestoredFromTray(); manager?.showMain(); };

  const createTray = (): void => {
    const iconPath = appIconPath();
    if (tray || !iconPath) return;
    const img = nativeImage.createFromPath(iconPath);
    tray = new Tray(process.platform === "win32" ? img.resize({ width: 16, height: 16 }) : img);
    tray.setToolTip("EVE 商人助手");
    tray.setContextMenu(Menu.buildFromTemplate([
      { label: "打开主窗口", click: showMainAndMarkReady },
      { label: "后台休眠省内存", type: "checkbox", checked: manager?.getTrayHibernateEnabled() ?? true, click: (item) => manager?.setTrayHibernateEnabled(item.checked) },
      { type: "separator" },
      { label: "退出", click: () => lifecycle.requestShutdown("tray_exit") },
    ]));
    tray.on("click", showMainAndMarkReady);
    tray.on("double-click", showMainAndMarkReady);
  };

  const notifyHiddenToTray = (): void => {
    lifecycle.markHiddenToTray();
    if (trayBalloonShown || !tray || process.platform !== "win32" || typeof tray.displayBalloon !== "function") return;
    trayBalloonShown = true;
    try { tray.displayBalloon({ iconType: "info", title: "EVE 商人助手", content: "应用已最小化到系统托盘，点击托盘图标可重新打开，右键可退出。" }); } catch { /* ignore */ }
  };

  const boot = async (): Promise<void> => {
    sidecar = new Sidecar({
      onCrash: () => lifecycle.markSidecarCrashed(),
      onRecovering: () => lifecycle.markSidecarRecovering(),
      onRestart: (info) => {
        if (lifecycle.isDrainingOrTerminated()) return;
        console.log(`[sidecar] 已重启，本地 API 端口 ${info.port}`);
        lifecycle.markSidecarRecovered();
        manager?.updateBackend({ apiBaseUrl: info.url, token: info.token });
      },
      onFatal: () => lifecycle.requestShutdown("sidecar_fatal"),
    });
    const sidecarPromise = sidecar.start();
    await app.whenReady();
    if (!isDev) {
      const appDir = app.isPackaged ? path.join(process.resourcesPath, "backend", "app") : path.resolve(__dirname, "..", "..");
      registerAppProtocol(path.join(appDir, "web", "dist"), app.getPath("userData"), () => manager?.getApiAuth().apiBaseUrl ?? "", appDir);
    }
    manager = buildManager();
    registerIpcHandlers(manager, () => lifecycle.requestShutdown("window_close"), hotkeys, notifyHiddenToTray);
    manager.createMain();
    hotkeys.registerAppraisal(readAppraisalHotkeySetting(app.getPath("userData")), () => {
      void clipboard.readText().then(
        (text) => manager?.toggleAppraisalWindow(text),
        (err) => {
          console.error("[clipboard] 读取剪贴板失败:", err);
          manager?.toggleAppraisalWindow("");
        },
      );
    });
    let info: SidecarInfo;
    try {
      info = await sidecarPromise;
    } catch (error) {
      lifecycle.markBootFailed();
      destroyTray();
      manager.destroyAll();
      await showCrashDialogAndRecover("启动失败", error instanceof Error ? error.message : String(error));
      lifecycle.requestShutdown("boot_failed");
      return;
    }
    if (lifecycle.isDrainingOrTerminated()) return;
    createTray();
    lifecycle.markReady();
    manager.updateBackend({ apiBaseUrl: info.url, token: info.token });
  };

  app.on("second-instance", showMainAndMarkReady);
  app.on("window-all-closed", () => {
    if (lifecycle.getState() === "HIDDEN_IN_TRAY") return;
    if (process.platform !== "darwin") lifecycle.requestShutdown("window_all_closed");
  });
  app.on("before-quit", (event) => lifecycle.handleBeforeQuit(event));
  app.on("will-quit", () => lifecycle.handleWillQuit());
  for (const sig of ["SIGINT", "SIGTERM"] as const) process.on(sig, () => lifecycle.requestShutdown("signal"));
  void boot().catch(async (error: unknown) => {
    lifecycle.markBootFailed();
    await showCrashDialogAndRecover("Electron 桌面壳启动失败", error instanceof Error ? error.message : String(error));
    lifecycle.requestShutdown("boot_failed");
  });
}
