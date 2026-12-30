import { beforeEach, describe, expect, it, vi } from "vitest";

const { mockState, openExternal, invokeMock, sendSyncMock, ipcListeners, FakeBrowserWindow } = vi.hoisted(() => {
  const mockState = {
    exposed: {} as Record<string, unknown>,
    createdWindowOpts: [] as Array<Record<string, unknown>>,
    lastWindowOpenHandler: null as ((details: { url: string }) => { action: string }) | null,
    lastWillNavigate: null as ((event: { preventDefault: () => void }, url: string) => void) | null,
  };
  const openExternal = vi.fn().mockResolvedValue(undefined);
  const invokeMock = vi.fn();
  const sendSyncMock = vi.fn(() => ({ apiBaseUrl: "http://127.0.0.1:19999", apiToken: "tok-xyz" }));
  const ipcListeners = new Map<string, Set<(...args: unknown[]) => void>>();

  class FakeBrowserWindow {
    webContents = {
      setWindowOpenHandler: vi.fn((cb: (details: { url: string }) => { action: string }) => {
        mockState.lastWindowOpenHandler = cb;
      }),
      on: vi.fn((ev: string, cb: (event: { preventDefault: () => void }, url: string) => void) => {
        if (ev === "will-navigate") mockState.lastWillNavigate = cb;
      }),
      send: vi.fn(),
      openDevTools: vi.fn(),
    };
    constructor(opts: Record<string, unknown>) {
      mockState.createdWindowOpts.push(opts);
    }
    loadURL = vi.fn().mockResolvedValue(undefined);
    on = vi.fn();
    once = vi.fn();
    show = vi.fn();
    showInactive = vi.fn();
    isVisible = vi.fn(() => true);
    focus = vi.fn();
    hide = vi.fn();
    close = vi.fn();
    destroy = vi.fn();
    setTitle = vi.fn();
    setMenuBarVisibility = vi.fn();
    isMinimized = vi.fn(() => false);
    restore = vi.fn();
    isDestroyed = vi.fn(() => false);
    isMaximized = vi.fn(() => false);
    isAlwaysOnTop = vi.fn(() => false);
    setAlwaysOnTop = vi.fn();
    minimize = vi.fn();
    maximize = vi.fn();
    unmaximize = vi.fn();
    getBounds = vi.fn(() => ({ x: 0, y: 0, width: 1200, height: 800 }));
  }

  return { mockState, openExternal, invokeMock, sendSyncMock, ipcListeners, FakeBrowserWindow };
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
  shell: { openExternal },
  contextBridge: {
    exposeInMainWorld: vi.fn((key: string, api: unknown) => {
      mockState.exposed[key] = api;
    }),
  },
  ipcRenderer: {
    invoke: invokeMock,
    sendSync: sendSyncMock,
    on: vi.fn((channel: string, listener: (...args: unknown[]) => void) => {
      let set = ipcListeners.get(channel);
      if (!set) {
        set = new Set();
        ipcListeners.set(channel, set);
      }
      set.add(listener);
    }),
    removeListener: vi.fn((channel: string, listener: (...args: unknown[]) => void) => {
      ipcListeners.get(channel)?.delete(listener);
    }),
  },
  app: { isPackaged: false, getPath: vi.fn(() => "/tmp") },
  dialog: { showErrorBox: vi.fn() },
}));

import { WindowManager } from "../window-manager";

describe("WindowManager security boundaries & preload bridge contract", () => {
  beforeEach(() => {
    mockState.createdWindowOpts.length = 0;
    ipcListeners.clear();
    sendSyncMock.mockReset();
    sendSyncMock.mockReturnValue({ apiBaseUrl: "http://127.0.0.1:19999", apiToken: "tok-xyz" });
    mockState.lastWindowOpenHandler = null;
    mockState.lastWillNavigate = null;
    for (const k of Object.keys(mockState.exposed)) delete mockState.exposed[k];
    vi.clearAllMocks();
  });

  it("enforces contextIsolation, sandbox, nodeIntegration=false and blocks cross-origin navigation", () => {
    const wm = new WindowManager({
      pageUrl: "http://127.0.0.1:18888/",
      apiBaseUrl: "http://127.0.0.1:18888",
      token: "secret-tok",
      preload: "/tmp/preload.js",
      stateFile: "/tmp/nonexistent-window-state.json",
    });

    wm.createMain();
    expect(mockState.createdWindowOpts.length).toBe(1);
    const wp = mockState.createdWindowOpts[0].webPreferences as Record<string, unknown>;
    expect(wp.contextIsolation).toBe(true);
    expect(wp.nodeIntegration).toBe(false);
    expect(wp.sandbox).toBe(true);

    expect(mockState.lastWindowOpenHandler).not.toBeNull();
    expect(mockState.lastWindowOpenHandler!({ url: "https://evil.example" })).toEqual({ action: "deny" });
    openExternal.mockClear();

    expect(mockState.lastWillNavigate).not.toBeNull();
    const prevent = vi.fn();
    mockState.lastWillNavigate!({ preventDefault: prevent }, "file:///etc/passwd");
    expect(prevent).toHaveBeenCalledTimes(1);
    expect(openExternal).not.toHaveBeenCalled();

    const preventHttps = vi.fn();
    mockState.lastWillNavigate!({ preventDefault: preventHttps }, "https://github.com/Hermannmayer");
    expect(preventHttps).toHaveBeenCalledTimes(1);
    expect(openExternal).toHaveBeenCalledWith("https://github.com/Hermannmayer");
  });

  it("preload exposes apiBaseUrl, apiToken via get_api_auth sync IPC and maps all 22 methods 1:1 to ipcRenderer.invoke channels", async () => {
    vi.resetModules();
    await import("../preload");

    const bridge = mockState.exposed.electronDesktop as Record<string, unknown>;
    expect(bridge).toBeDefined();
    expect(bridge.apiBaseUrl).toBe("http://127.0.0.1:19999");
    expect(bridge.apiToken).toBe("tok-xyz");
    const nonInvokeKeys = new Set(["on_backend_ready", "emit_window_event", "get_open_tool_windows", "on_window_event"]);
    const fnKeys = Object.keys(bridge).filter((k) => typeof bridge[k] === "function" && !nonInvokeKeys.has(k));
    expect(fnKeys.length).toBe(22);
    for (const k of nonInvokeKeys) expect(typeof bridge[k]).toBe("function");

    for (const key of fnKeys) {
      invokeMock.mockClear();
      (bridge[key] as (...args: unknown[]) => unknown)("arg1", "arg2");
      expect(invokeMock).toHaveBeenCalledTimes(1);
      expect(invokeMock.mock.calls[0][0]).toBe(key);
    }
  });

  it("hides reusable tool windows on close, reuses them on reopen, and destroys all on exit", () => {
    let draining = false;
    const wm = new WindowManager({
      pageUrl: "http://127.0.0.1:18888/",
      apiBaseUrl: "http://127.0.0.1:18888",
      token: "secret-tok",
      preload: "/tmp/preload.js",
      stateFile: "/tmp/nonexistent-window-state.json",
      isDrainingOrTerminated: () => draining,
    });

    const first = wm.openToolWindow("procurement", "/window/procurement", "Procurement") as {
      ok: boolean;
      reused: boolean;
    };
    expect(first.ok).toBe(true);
    expect(first.reused).toBe(false);

    const toolWin = (wm as unknown as { tools: Map<string, { window: FakeBrowserWindow }> }).tools.get("procurement")!.window;
    expect(wm.closeWindow(toolWin as unknown as Electron.BrowserWindow, vi.fn())).toEqual({ ok: true });
    expect(toolWin.hide).toHaveBeenCalledTimes(1);
    expect(toolWin.close).not.toHaveBeenCalled();

    const reopened = wm.openToolWindow("procurement", "/window/procurement", "Procurement") as {
      ok: boolean;
      reused: boolean;
    };
    expect(reopened.ok).toBe(true);
    expect(reopened.reused).toBe(true);
    expect(toolWin.show).toHaveBeenCalledTimes(1);

    draining = true;
    wm.prepareQuit();
    const closePrevent = vi.fn();
    const closeCb = toolWin.on.mock.calls.find(([ev]: [string]) => ev === "close")?.[1] as
      | ((e: { preventDefault: () => void }) => void)
      | undefined;
    closeCb?.({ preventDefault: closePrevent });
    expect(closePrevent).not.toHaveBeenCalled();

    wm.destroyAll();
    expect(toolWin.destroy).toHaveBeenCalledTimes(1);
  });

  it("broadcasts backend_ready to main and tool windows on updateBackend without recreating windows", () => {
    const wm = new WindowManager({
      pageUrl: "app://eve/",
      apiBaseUrl: "",
      token: "",
      preload: "/tmp/preload.js",
      stateFile: "/tmp/nonexistent-window-state.json",
    });

    const mainWin = wm.createMain() as unknown as FakeBrowserWindow;
    wm.openToolWindow("procurement", "/window/procurement", "Procurement");
    const toolWin = (wm as unknown as { tools: Map<string, { window: FakeBrowserWindow }> }).tools.get("procurement")!.window;

    wm.updateBackend({ apiBaseUrl: "http://127.0.0.1:18889", token: "tok-update" });
    expect(wm.getApiAuth()).toEqual({ apiBaseUrl: "http://127.0.0.1:18889", apiToken: "tok-update" });
    expect(wm.getPageOrigin()).toBe("app://eve");
    expect(mainWin.webContents.send).toHaveBeenCalledWith("backend_ready", {
      apiBaseUrl: "http://127.0.0.1:18889",
      apiToken: "tok-update",
    });
    expect(toolWin.webContents.send).toHaveBeenCalledWith("backend_ready", {
      apiBaseUrl: "http://127.0.0.1:18889",
      apiToken: "tok-update",
    });
    expect(mockState.createdWindowOpts.length).toBe(2);
  });

  it("preload replays cached backend_ready when sidecar resolves before renderer subscribes", async () => {
    sendSyncMock.mockReturnValue({ apiBaseUrl: "", apiToken: "" });
    vi.resetModules();
    await import("../preload");

    const emitReady = (auth: { apiBaseUrl: string; apiToken: string }) => {
      for (const listener of Array.from(ipcListeners.get("backend_ready") ?? [])) {
        listener({}, auth);
      }
    };
    emitReady({ apiBaseUrl: "http://127.0.0.1:18777", apiToken: "tok-early" });

    const bridge = mockState.exposed.electronDesktop as {
      on_backend_ready: (cb: (auth: { apiBaseUrl: string; apiToken: string }) => void) => () => void;
    };
    const received: Array<{ apiBaseUrl: string; apiToken: string }> = [];
    const unsub = bridge.on_backend_ready((auth) => received.push(auth));
    await Promise.resolve();
    expect(received).toEqual([{ apiBaseUrl: "http://127.0.0.1:18777", apiToken: "tok-early" }]);
    unsub();
  });

  it("preload pulls latest auth via get_api_auth if sidecar finished before subscribe without event", async () => {
    sendSyncMock
      .mockReturnValueOnce({ apiBaseUrl: "", apiToken: "" })
      .mockReturnValueOnce({ apiBaseUrl: "http://127.0.0.1:18780", apiToken: "tok-pulled" });
    vi.resetModules();
    await import("../preload");

    const bridge = mockState.exposed.electronDesktop as {
      on_backend_ready: (cb: (auth: { apiBaseUrl: string; apiToken: string }) => void) => () => void;
    };
    const received: Array<{ apiBaseUrl: string; apiToken: string }> = [];
    const unsub = bridge.on_backend_ready((auth) => received.push(auth));
    await Promise.resolve();
    expect(received).toEqual([{ apiBaseUrl: "http://127.0.0.1:18780", apiToken: "tok-pulled" }]);
    unsub();
  });

  it("preload notifies renderer when sidecar resolves after subscribe and stops after unsubscribe", async () => {
    sendSyncMock.mockReturnValue({ apiBaseUrl: "", apiToken: "" });
    vi.resetModules();
    await import("../preload");

    const bridge = mockState.exposed.electronDesktop as {
      on_backend_ready: (cb: (auth: { apiBaseUrl: string; apiToken: string }) => void) => () => void;
    };
    const received: Array<{ apiBaseUrl: string; apiToken: string }> = [];
    const unsub = bridge.on_backend_ready((auth) => received.push(auth));
    await Promise.resolve();
    expect(received).toEqual([]);

    for (const listener of Array.from(ipcListeners.get("backend_ready") ?? [])) {
      listener({}, { apiBaseUrl: "http://127.0.0.1:18778", apiToken: "tok-late" });
    }
    expect(received).toEqual([{ apiBaseUrl: "http://127.0.0.1:18778", apiToken: "tok-late" }]);

    unsub();
    for (const listener of Array.from(ipcListeners.get("backend_ready") ?? [])) {
      listener({}, { apiBaseUrl: "http://127.0.0.1:18779", apiToken: "tok-after-unsub" });
    }
    expect(received).toHaveLength(1);
  });
});
