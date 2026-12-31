/** WindowManager 托盘延迟休眠、唤醒重建与 LifecycleCoordinator 守卫回归测试。 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const { createdWindows, FakeBrowserWindow } = vi.hoisted(() => {
  const createdWindows: FakeBrowserWindow[] = [];

  class FakeBrowserWindow {
    visible = true;
    destroyed = false;
    webContents = {
      setWindowOpenHandler: vi.fn(),
      on: vi.fn(),
      send: vi.fn(),
    };
    constructor(_opts: Record<string, unknown>) {
      createdWindows.push(this);
    }
    loadURL = vi.fn().mockResolvedValue(undefined);
    on = vi.fn();
    once = vi.fn();
    show = vi.fn(() => { this.visible = true; });
    hide = vi.fn(() => { this.visible = false; });
    focus = vi.fn();
    destroy = vi.fn(() => { this.destroyed = true; this.visible = false; });
    isVisible = vi.fn(() => this.visible);
    isDestroyed = vi.fn(() => this.destroyed);
    isMinimized = vi.fn(() => false);
    restore = vi.fn();
    isMaximized = vi.fn(() => false);
    isAlwaysOnTop = vi.fn(() => false);
    setAlwaysOnTop = vi.fn();
    getBounds = vi.fn(() => ({ x: 100, y: 100, width: 1200, height: 800 }));
  }

  return { createdWindows, FakeBrowserWindow };
});

vi.mock("electron", () => ({
  BrowserWindow: FakeBrowserWindow,
  screen: {
    getPrimaryDisplay: vi.fn(() => ({ workArea: { x: 0, y: 0, width: 1920, height: 1080 } })),
    getAllDisplays: vi.fn(() => [{ workArea: { x: 0, y: 0, width: 1920, height: 1080 } }]),
    getDisplayMatching: vi.fn(() => ({ workArea: { x: 0, y: 0, width: 1920, height: 1080 } })),
    getCursorScreenPoint: vi.fn(() => ({ x: 100, y: 100 })),
    getDisplayNearestPoint: vi.fn(() => ({ workArea: { x: 0, y: 0, width: 1920, height: 1080 } })),
  },
  shell: { openExternal: vi.fn() },
  app: { isPackaged: false, getPath: vi.fn(() => os.tmpdir()) },
}));

import { LifecycleCoordinator } from "../lifecycle-coordinator";
import { WindowManager } from "../window-manager";

function makeTempStateFile(): string {
  return path.join(os.tmpdir(), `eve-winstate-${Date.now()}-${Math.random().toString(16).slice(2)}.json`);
}

describe("WindowManager tray hibernate", () => {
  const tempFiles: string[] = [];

  beforeEach(() => {
    vi.useFakeTimers();
    createdWindows.length = 0;
  });

  afterEach(() => {
    vi.useRealTimers();
    for (const f of tempFiles.splice(0)) {
      fs.rmSync(f, { force: true });
    }
  });

  it("cancels hibernate when showMain is called before grace period expires", () => {
    const stateFile = makeTempStateFile();
    tempFiles.push(stateFile);
    const onHibernate = vi.fn();
    const wm = new WindowManager({
      pageUrl: "app://eve/",
      apiBaseUrl: "http://127.0.0.1:18888",
      token: "tok",
      preload: "/tmp/preload.js",
      stateFile,
      trayHibernateDelayMs: 60_000,
      onHibernate,
    });

    const win = wm.createMain() as unknown as FakeBrowserWindow;
    wm.hideMain();
    expect(win.hide).toHaveBeenCalledTimes(1);

    vi.advanceTimersByTime(30_000);
    wm.showMain();
    expect(win.show).toHaveBeenCalledTimes(1);
    expect(win.focus).toHaveBeenCalledTimes(1);

    vi.advanceTimersByTime(60_000);
    expect(win.destroy).not.toHaveBeenCalled();
    expect(onHibernate).not.toHaveBeenCalled();
  });

  it("hibernates main window after grace period, ignores window-all-closed in tray, and recreates on showMain", () => {
    const stateFile = makeTempStateFile();
    tempFiles.push(stateFile);
    const onHibernate = vi.fn();
    const quitApp = vi.fn();
    const wm = new WindowManager({
      pageUrl: "app://eve/",
      apiBaseUrl: "http://127.0.0.1:18888",
      token: "tok",
      preload: "/tmp/preload.js",
      stateFile,
      trayHibernateDelayMs: 60_000,
      onHibernate,
    });
    const lc = new LifecycleCoordinator({
      prepareQuit: vi.fn(),
      hideMain: () => wm.hideMain(),
      destroyAll: () => wm.destroyAll(),
      destroyTray: vi.fn(),
      unregisterHotkeys: vi.fn(),
      unregisterIpc: vi.fn(),
      isSidecarRunning: () => false,
      stopSidecarGraceful: async () => {},
      stopSidecarForce: vi.fn(),
      quitApp,
    });

    lc.markReady();
    const first = wm.createMain() as unknown as FakeBrowserWindow;
    lc.markHiddenToTray();
    wm.hideMain();

    vi.advanceTimersByTime(60_000);
    expect(first.destroy).toHaveBeenCalledTimes(1);
    expect(wm.mainWindow).toBeNull();
    expect(onHibernate).toHaveBeenCalledTimes(1);
    expect(fs.existsSync(stateFile)).toBe(true);

    // 模拟 main.ts 中 window-all-closed 守卫
    if (lc.getState() !== "HIDDEN_IN_TRAY") {
      lc.requestShutdown("window_all_closed");
    }
    expect(quitApp).not.toHaveBeenCalled();

    lc.markRestoredFromTray();
    wm.showMain();
    expect(lc.getState()).toBe("READY");
    expect(createdWindows).toHaveLength(2);
    expect(wm.mainWindow).not.toBeNull();
  });

  it("does not hibernate when trayHibernate toggle is disabled", () => {
    const stateFile = makeTempStateFile();
    tempFiles.push(stateFile);
    const onHibernate = vi.fn();
    const wm = new WindowManager({
      pageUrl: "app://eve/",
      apiBaseUrl: "http://127.0.0.1:18888",
      token: "tok",
      preload: "/tmp/preload.js",
      stateFile,
      trayHibernateDelayMs: 10_000,
      onHibernate,
    });

    const win = wm.createMain() as unknown as FakeBrowserWindow;
    expect(wm.getTrayHibernateEnabled()).toBe(true);
    wm.setTrayHibernateEnabled(false);
    expect(wm.getTrayHibernateEnabled()).toBe(false);

    wm.hideMain();
    vi.advanceTimersByTime(20_000);
    expect(win.destroy).not.toHaveBeenCalled();
    expect(onHibernate).not.toHaveBeenCalled();
  });

  it("clears pending hibernate timer on destroyAll", () => {
    const stateFile = makeTempStateFile();
    tempFiles.push(stateFile);
    const onHibernate = vi.fn();
    const wm = new WindowManager({
      pageUrl: "app://eve/",
      apiBaseUrl: "http://127.0.0.1:18888",
      token: "tok",
      preload: "/tmp/preload.js",
      stateFile,
      trayHibernateDelayMs: 10_000,
      onHibernate,
    });

    wm.createMain();
    wm.hideMain();
    wm.destroyAll();
    vi.advanceTimersByTime(20_000);
    expect(onHibernate).not.toHaveBeenCalled();
  });
});
