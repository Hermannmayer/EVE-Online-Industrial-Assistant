import { beforeEach, describe, expect, it, vi } from "vitest";

const { handlers, openExternal, showItemInFolder, openPath, writeText, readText } = vi.hoisted(() => ({
  handlers: new Map<string, (...args: unknown[]) => unknown>(),
  openExternal: vi.fn().mockResolvedValue(undefined),
  showItemInFolder: vi.fn(),
  openPath: vi.fn().mockResolvedValue(""),
  writeText: vi.fn(),
  readText: vi.fn(() => "clip-text"),
}));

vi.mock("electron", () => ({
  app: { quit: vi.fn(), isPackaged: false, getPath: vi.fn(() => "/tmp") },
  BrowserWindow: { fromWebContents: vi.fn(() => null) },
  clipboard: { writeText, readText },
  shell: { openExternal, showItemInFolder, openPath },
  ipcMain: {
    handle: vi.fn((ch: string, fn: (...args: unknown[]) => unknown) => {
      handlers.set(ch, fn);
    }),
    removeHandler: vi.fn((ch: string) => {
      handlers.delete(ch);
    }),
  },
}));

import { registerIpcHandlers, unregisterIpcHandlers } from "../ipc-handlers";

function makeFakeManager() {
  return {
    minimizeMain: vi.fn(),
    toggleMaximize: vi.fn(() => ({ maximized: true })),
    mainState: vi.fn(() => ({ maximized: false, onTop: false })),
    setMainOnTop: vi.fn((v: boolean) => ({ onTop: v })),
    hideMain: vi.fn(),
    openToolWindow: vi.fn(() => ({ ok: true })),
    setToolOnTop: vi.fn(() => ({ ok: true })),
    getToolOnTop: vi.fn(() => ({ onTop: false })),
    closeToolWindow: vi.fn(() => ({ ok: true })),
    minimizeWindow: vi.fn(() => ({ ok: true })),
    toggleMaximizeWindow: vi.fn(() => ({ maximized: false })),
    getWindowState: vi.fn(() => ({ maximized: false, onTop: false })),
    setWindowOnTop: vi.fn(() => ({ onTop: true })),
    closeWindow: vi.fn(() => ({ ok: true })),
  } as unknown as Parameters<typeof registerIpcHandlers>[0];
}

describe("ipc-handlers runtime security & channel contract", () => {
  beforeEach(() => {
    handlers.clear();
    vi.clearAllMocks();
  });

  it("registers all 20 IPC channels and cleans them up on unregister", () => {
    registerIpcHandlers(makeFakeManager(), vi.fn());
    expect(handlers.size).toBe(20);
    expect(handlers.has("open_external_url")).toBe(true);
    expect(handlers.has("open_path_in_explorer")).toBe(true);

    unregisterIpcHandlers();
    expect(handlers.size).toBe(0);
  });

  it("open_external_url allows only http/https and blocks dangerous schemes", async () => {
    registerIpcHandlers(makeFakeManager(), vi.fn());
    const openUrl = handlers.get("open_external_url")!;

    for (const bad of ["file:///etc/passwd", "javascript:alert(1)", "cmd:/c calc", "", "not-a-url"]) {
      const res = (await openUrl({}, bad)) as { ok: boolean };
      expect(res.ok).toBe(false);
    }
    expect(openExternal).not.toHaveBeenCalled();

    const okHttps = (await openUrl({}, "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant")) as {
      ok: boolean;
    };
    const okHttp = (await openUrl({}, "http://127.0.0.1:8000/api/health")) as { ok: boolean };
    expect(okHttps.ok).toBe(true);
    expect(okHttp.ok).toBe(true);
    expect(openExternal).toHaveBeenCalledTimes(2);
  });

  it("open_path_in_explorer rejects non-existent paths without invoking shell", async () => {
    registerIpcHandlers(makeFakeManager(), vi.fn());
    const openExplorer = handlers.get("open_path_in_explorer")!;
    const res = (await openExplorer({}, "/nonexistent/path/that/does/not/exist.txt")) as { ok: boolean };
    expect(res.ok).toBe(false);
    expect(showItemInFolder).not.toHaveBeenCalled();
    expect(openPath).not.toHaveBeenCalled();
  });
});
