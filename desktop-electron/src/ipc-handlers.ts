import { app, BrowserWindow, clipboard, ipcMain, shell } from "electron";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { safeOrigin } from "./app-protocol";
import type { HotkeyManager } from "./hotkeys";
import type { WindowManager } from "./window-manager";

function isTrustedSender(event: Electron.IpcMainEvent, manager: WindowManager): boolean {
  const auth = manager.getApiAuth();
  const senderUrl = event.senderFrame?.url || "";
  const isMainFrame = event.senderFrame === event.sender.mainFrame;
  const origin = senderUrl ? safeOrigin(senderUrl) : "";
  const apiOrigin = auth.apiBaseUrl ? safeOrigin(auth.apiBaseUrl) : "";
  const pageOrigin = manager.getPageOrigin();
  return Boolean(isMainFrame && origin && ((pageOrigin && origin === pageOrigin) || (apiOrigin && origin === apiOrigin)));
}

export function registerIpcHandlers(
  manager: WindowManager,
  quit: () => void,
  hotkeys?: HotkeyManager,
  onHideToTray?: () => void,
): void {
  ipcMain.on("get_api_auth", (event) => {
    event.returnValue = isTrustedSender(event, manager) ? manager.getApiAuth() : { apiBaseUrl: "", apiToken: "" };
  });
  ipcMain.on("get_open_tool_windows", (event) => {
    event.returnValue = isTrustedSender(event, manager) ? manager.getOpenToolKeys() : [];
  });
  ipcMain.on("window_bus_emit", (event, channel: string, payload: unknown) => {
    if (isTrustedSender(event, manager) && typeof channel === "string" && channel) {
      manager.broadcastEvent(channel, payload, event.sender);
    }
  });
  ipcMain.handle("is_desktop", () => true);
  ipcMain.handle("window_minimize", () => {
    manager.minimizeMain();
    return { ok: true };
  });
  ipcMain.handle("window_toggle_maximize", () => manager.toggleMaximize());
  ipcMain.handle("window_get_state", () => manager.mainState());
  ipcMain.handle("window_set_on_top", (_event, onTop: boolean) => manager.setMainOnTop(Boolean(onTop)));
  ipcMain.handle("window_hide_to_tray", () => {
    manager.hideMain();
    onHideToTray?.();
    return { ok: true };
  });
  ipcMain.handle("window_close", () => {
    quit();
    return { ok: true };
  });
  ipcMain.handle(
    "open_tool_window",
    (_event, key: string, targetPath: string, title: string, width?: number, height?: number, onTop?: boolean) =>
      manager.openToolWindow(String(key || ""), String(targetPath || "/"), String(title || "工具窗口"), width, height, onTop)
  );
  ipcMain.handle("set_tool_on_top", (_event, key: string, onTop: boolean) =>
    manager.setToolOnTop(String(key || ""), Boolean(onTop))
  );
  ipcMain.handle("get_tool_on_top", (_event, key: string) => manager.getToolOnTop(String(key || "")));
  ipcMain.handle("close_tool_window", (_event, key: string) => manager.closeToolWindow(String(key || "")));
  ipcMain.handle("current_window_minimize", (event) =>
    manager.minimizeWindow(BrowserWindow.fromWebContents(event.sender))
  );
  ipcMain.handle("current_window_toggle_maximize", (event) =>
    manager.toggleMaximizeWindow(BrowserWindow.fromWebContents(event.sender))
  );
  ipcMain.handle("current_window_get_state", (event) =>
    manager.getWindowState(BrowserWindow.fromWebContents(event.sender))
  );
  ipcMain.handle("current_window_set_on_top", (event, onTop: boolean) =>
    manager.setWindowOnTop(BrowserWindow.fromWebContents(event.sender), Boolean(onTop))
  );
  ipcMain.handle("current_window_close", (event) =>
    manager.closeWindow(BrowserWindow.fromWebContents(event.sender), quit)
  );
  ipcMain.handle("open_external_url", async (_event, rawUrl: string) => {
    try {
      const url = new URL(String(rawUrl || ""));
      if (url.protocol !== "https:" && url.protocol !== "http:") return { ok: false, error: "仅允许 https/http 外部链接" };
      await shell.openExternal(url.toString());
      return { ok: true };
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : "无效链接" };
    }
  });
  ipcMain.handle("open_path_in_explorer", async (_event, rawPath: string) => {
    try {
      const target = path.resolve(String(rawPath || ""));
      if (!fs.existsSync(target)) return { ok: false, error: "路径不存在" };
      const realTarget = fs.realpathSync(target);
      const allowedRoots = [app.getPath("userData"), app.getAppPath(), path.join(os.homedir(), ".eve-assistant")]
        .filter((p): p is string => Boolean(p) && fs.existsSync(p))
        .map((p) => fs.realpathSync(p));
      const inAllowedRoot = allowedRoots.some(
        (root) => realTarget === root || realTarget.startsWith(root + path.sep),
      );
      if (!inAllowedRoot) return { ok: false, error: "仅允许打开应用数据目录内路径" };
      if (fs.statSync(realTarget).isDirectory()) {
        const failure = await shell.openPath(realTarget);
        return failure ? { ok: false, error: failure } : { ok: true };
      }
      shell.showItemInFolder(realTarget);
      return { ok: true };
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : "无法打开路径" };
    }
  });
  ipcMain.handle("read_clipboard", async () => ({ ok: true, text: await clipboard.readText() }));
  ipcMain.handle("write_clipboard", async (_event, text: string) => {
    await clipboard.writeText(String(text ?? ""));
    return { ok: true };
  });
  ipcMain.handle("set_appraisal_hotkey", (_event, hotkey: string) => {
    if (!hotkeys) return { accelerator: String(hotkey ?? ""), registered: false, conflict: false };
    return hotkeys.rebindAppraisal(String(hotkey ?? ""));
  });
  ipcMain.handle("get_appraisal_hotkey_status", () => {
    if (!hotkeys) return { accelerator: "", registered: false, conflict: false };
    return hotkeys.getStatus();
  });
}

export function unregisterIpcHandlers(): void {
  for (const ch of ["get_api_auth", "get_open_tool_windows", "window_bus_emit"]) ipcMain.removeAllListeners(ch);
  for (const name of [
    "is_desktop", "window_minimize", "window_toggle_maximize", "window_get_state", "window_set_on_top",
    "window_hide_to_tray", "window_close", "open_tool_window", "set_tool_on_top", "get_tool_on_top",
    "close_tool_window", "current_window_minimize", "current_window_toggle_maximize", "current_window_get_state",
    "current_window_set_on_top", "current_window_close", "open_external_url", "open_path_in_explorer",
    "read_clipboard", "write_clipboard", "set_appraisal_hotkey", "get_appraisal_hotkey_status",
  ]) ipcMain.removeHandler(name);
}

export function quitApplication(): void {
  app.quit();
}
