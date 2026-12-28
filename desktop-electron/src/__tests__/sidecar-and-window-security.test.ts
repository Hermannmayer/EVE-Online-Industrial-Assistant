import { beforeEach, describe, expect, it, vi } from "vitest";

const { mockState, openExternal, invokeMock, FakeBrowserWindow } = vi.hoisted(() => {
  const mockState = {
    exposed: {} as Record<string, unknown>,
    createdWindowOpts: [] as Array<Record<string, unknown>>,
    lastWindowOpenHandler: null as ((details: { url: string }) => { action: string }) | null,
    lastWillNavigate: null as ((event: { preventDefault: () => void }, url: string) => void) | null,
  };
  const openExternal = vi.fn().mockResolvedValue(undefined);
  const invokeMock = vi.fn();

  class FakeBrowserWindow {
    webContents = {
      setWindowOpenHandler: vi.fn((cb: (details: { url: string }) => { action: string }) => {
        mockState.lastWindowOpenHandler = cb;
      }),
      on: vi.fn((ev: string, cb: (event: { preventDefault: () => void }, url: string) => void) => {
        if (ev === "will-navigate") mockState.lastWillNavigate = cb;
      }),
      openDevTools: vi.fn(),
    };
    constructor(opts: Record<string, unknown>) {
      mockState.createdWindowOpts.push(opts);
    }
    loadURL = vi.fn().mockResolvedValue(undefined);
    on = vi.fn();
    once = vi.fn();
    show = vi.fn();
    focus = vi.fn();
    hide = vi.fn();
    close = vi.fn();
    destroy = vi.fn();
    isDestroyed = vi.fn(() => false);
    isMaximized = vi.fn(() => false);
    isAlwaysOnTop = vi.fn(() => false);
    setAlwaysOnTop = vi.fn();
    minimize = vi.fn();
    maximize = vi.fn();
    unmaximize = vi.fn();
    getBounds = vi.fn(() => ({ x: 0, y: 0, width: 1200, height: 800 }));
  }

  return { mockState, openExternal, invokeMock, FakeBrowserWindow };
});

vi.mock("electron", () => ({
  BrowserWindow: FakeBrowserWindow,
  screen: {
    getPrimaryDisplay: vi.fn(() => ({ workArea: { x: 0, y: 0, width: 1920, height: 1080 } })),
    getAllDisplays: vi.fn(() => [{ workArea: { x: 0, y: 0, width: 1920, height: 1080 } }]),
    getDisplayMatching: vi.fn(() => ({ workArea: { x: 0, y: 0, width: 1920, height: 1080 } })),
  },
  shell: { openExternal },
  contextBridge: {
    exposeInMainWorld: vi.fn((key: string, api: unknown) => {
      mockState.exposed[key] = api;
    }),
  },
  ipcRenderer: {
    invoke: invokeMock,
  },
  app: { isPackaged: false, getPath: vi.fn(() => "/tmp") },
  dialog: { showErrorBox: vi.fn() },
}));

import { WindowManager } from "../window-manager";

describe("WindowManager security boundaries & preload bridge contract", () => {
  beforeEach(() => {
    mockState.createdWindowOpts.length = 0;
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

  it("preload exposes apiBaseUrl, apiToken and maps all 20 methods 1:1 to ipcRenderer.invoke channels", async () => {
    const origArgv = process.argv;
    process.argv = [
      "electron",
      "--eve-api-base=http://127.0.0.1:19999",
      "--eve-api-token=tok-xyz",
    ];
    try {
      vi.resetModules();
      await import("../preload");
    } finally {
      process.argv = origArgv;
    }

    const bridge = mockState.exposed.electronDesktop as Record<string, unknown>;
    expect(bridge).toBeDefined();
    expect(bridge.apiBaseUrl).toBe("http://127.0.0.1:19999");
    expect(bridge.apiToken).toBe("tok-xyz");
    const fnKeys = Object.keys(bridge).filter((k) => typeof bridge[k] === "function");
    expect(fnKeys.length).toBe(20);

    for (const key of fnKeys) {
      invokeMock.mockClear();
      (bridge[key] as (...args: unknown[]) => unknown)("arg1", "arg2");
      expect(invokeMock).toHaveBeenCalledTimes(1);
      expect(invokeMock.mock.calls[0][0]).toBe(key);
    }
  });
});
