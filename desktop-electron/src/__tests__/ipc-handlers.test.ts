import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { handlers, syncHandlers, openExternal, showItemInFolder, openPath, writeText, readText, mockState } = vi.hoisted(() => ({
  handlers: new Map<string, (...args: unknown[]) => unknown>(),
  syncHandlers: new Map<string, (...args: unknown[]) => unknown>(),
  openExternal: vi.fn().mockResolvedValue(undefined),
  showItemInFolder: vi.fn(),
  openPath: vi.fn().mockResolvedValue(""),
  writeText: vi.fn(async () => undefined),
  readText: vi.fn(async () => "clip-text"),
  mockState: { allowedRoot: "/tmp" },
}));

vi.mock("electron", () => ({
  app: {
    quit: vi.fn(),
    isPackaged: false,
    getPath: vi.fn(() => mockState.allowedRoot),
    getAppPath: vi.fn(() => mockState.allowedRoot),
  },
  BrowserWindow: { fromWebContents: vi.fn(() => null) },
  clipboard: { writeText, readText },
  shell: { openExternal, showItemInFolder, openPath },
  ipcMain: {
    on: vi.fn((ch: string, fn: (...args: unknown[]) => unknown) => {
      syncHandlers.set(ch, fn);
    }),
    removeAllListeners: vi.fn((ch?: string) => {
      if (ch) syncHandlers.delete(ch);
      else syncHandlers.clear();
    }),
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
    getApiAuth: vi.fn(() => ({ apiBaseUrl: "http://127.0.0.1:19999", apiToken: "tok-xyz" })),
    getPageOrigin: vi.fn(() => "app://eve"),
  } as unknown as Parameters<typeof registerIpcHandlers>[0];
}

function trustedEvent(url = "app://eve/dashboard") {
  const frame = { url };
  return { senderFrame: frame, sender: { mainFrame: frame } };
}

describe("ipc-handlers runtime security & channel contract", () => {
  let tmpDir: string;

  beforeEach(() => {
    handlers.clear();
    syncHandlers.clear();
    vi.clearAllMocks();
    tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "eve-ipc-test-"));
    mockState.allowedRoot = tmpDir;
  });

  afterEach(() => {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  });

  it("registers all 22 IPC channels and cleans them up on unregister", () => {
    registerIpcHandlers(makeFakeManager(), vi.fn());
    expect(handlers.size).toBe(22);
    expect(handlers.has("open_external_url")).toBe(true);
    expect(handlers.has("open_path_in_explorer")).toBe(true);
    expect(handlers.has("set_appraisal_hotkey")).toBe(true);
    expect(handlers.has("get_appraisal_hotkey_status")).toBe(true);

    unregisterIpcHandlers();
    expect(handlers.size).toBe(0);
  });

  it("open_external_url allows only http/https and blocks dangerous schemes", async () => {
    registerIpcHandlers(makeFakeManager(), vi.fn());
    const openUrl = handlers.get("open_external_url")!;

    for (const bad of ["file:///etc/passwd", "javascript:alert(1)", "cmd:/c calc", "", "not-a-url"]) {
      const res = (await openUrl(trustedEvent(), bad)) as { ok: boolean };
      expect(res.ok).toBe(false);
    }
    expect(openExternal).not.toHaveBeenCalled();

    const okHttps = (await openUrl(trustedEvent(), "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant")) as {
      ok: boolean;
    };
    const okHttp = (await openUrl(trustedEvent(), "http://127.0.0.1:8000/api/health")) as { ok: boolean };
    expect(okHttps.ok).toBe(true);
    expect(okHttp.ok).toBe(true);
    expect(openExternal).toHaveBeenCalledTimes(2);
  });

  it("open_path_in_explorer rejects non-existent/outside paths and dispatches allowed file/dir paths", async () => {
    registerIpcHandlers(makeFakeManager(), vi.fn());
    const openExplorer = handlers.get("open_path_in_explorer")!;
    const missing = (await openExplorer(trustedEvent(), path.join(tmpDir, "missing.txt"))) as { ok: boolean };
    expect(missing.ok).toBe(false);
    expect(showItemInFolder).not.toHaveBeenCalled();
    expect(openPath).not.toHaveBeenCalled();

    const outsideDir = fs.mkdtempSync(path.join(os.tmpdir(), "eve-ipc-outside-"));
    try {
      const outsideFile = path.join(outsideDir, "secret.txt");
      fs.writeFileSync(outsideFile, "secret");
      const blocked = (await openExplorer(trustedEvent(), outsideFile)) as { ok: boolean };
      expect(blocked.ok).toBe(false);
      expect(showItemInFolder).not.toHaveBeenCalled();
      expect(openPath).not.toHaveBeenCalled();
    } finally {
      fs.rmSync(outsideDir, { recursive: true, force: true });
    }

    const sampleFile = path.join(tmpDir, "sample.txt");
    fs.writeFileSync(sampleFile, "ok");
    const realSampleFile = fs.realpathSync(sampleFile);
    const realTmpDir = fs.realpathSync(tmpDir);
    const fileRes = (await openExplorer(trustedEvent(), sampleFile)) as { ok: boolean };
    expect(fileRes.ok).toBe(true);
    expect(showItemInFolder).toHaveBeenCalledWith(realSampleFile);

    const dirRes = (await openExplorer(trustedEvent(), tmpDir)) as { ok: boolean };
    expect(dirRes.ok).toBe(true);
    expect(openPath).toHaveBeenCalledWith(realTmpDir);
  });

  it("supports clipboard read/write IPC handlers", async () => {
    registerIpcHandlers(makeFakeManager(), vi.fn());
    const readCb = handlers.get("read_clipboard")!;
    const writeCb = handlers.get("write_clipboard")!;

    expect(await readCb(trustedEvent())).toEqual({ ok: true, text: "clip-text" });
    expect(await writeCb(trustedEvent(), "hello")).toEqual({ ok: true });
    expect(writeText).toHaveBeenCalledWith("hello");
  });

  it("rejects untrusted sender origins and subframes on handleTrusted IPC channels", async () => {
    const manager = makeFakeManager();
    const quit = vi.fn();
    registerIpcHandlers(manager, quit);
    const evilEvent = trustedEvent("https://evil.example/");
    const mainFrame = { url: "app://eve/" };
    const subFrameEvent = { senderFrame: { url: "app://eve/frame" }, sender: { mainFrame } };

    for (const ch of ["is_desktop", "window_close", "read_clipboard", "open_external_url", "open_path_in_explorer"]) {
      const fn = handlers.get(ch)!;
      expect(() => fn(evilEvent)).toThrow("不受信任的 IPC 调用来源");
      expect(() => fn(subFrameEvent)).toThrow("不受信任的 IPC 调用来源");
    }
    expect(quit).not.toHaveBeenCalled();
    expect(openExternal).not.toHaveBeenCalled();
  });

  it("open_path_in_explorer includes EVE_ASSISTANT_APP_ROOT as an allowed root", async () => {
    const envRoot = fs.mkdtempSync(path.join(os.tmpdir(), "eve-ipc-envroot-"));
    const prev = process.env.EVE_ASSISTANT_APP_ROOT;
    process.env.EVE_ASSISTANT_APP_ROOT = envRoot;
    try {
      const targetFile = path.join(envRoot, "export.zip");
      fs.writeFileSync(targetFile, "zip");
      registerIpcHandlers(makeFakeManager(), vi.fn());
      const res = (await handlers.get("open_path_in_explorer")!(trustedEvent(), targetFile)) as { ok: boolean };
      expect(res.ok).toBe(true);
      expect(showItemInFolder).toHaveBeenCalledWith(fs.realpathSync(targetFile));
    } finally {
      if (prev === undefined) delete process.env.EVE_ASSISTANT_APP_ROOT;
      else process.env.EVE_ASSISTANT_APP_ROOT = prev;
      fs.rmSync(envRoot, { recursive: true, force: true });
    }
  });

  it("get_api_auth returns credentials only for same-origin main frame", () => {
    registerIpcHandlers(makeFakeManager(), vi.fn());
    const getApiAuth = syncHandlers.get("get_api_auth")!;

    const mainFrame = { url: "app://eve/dashboard" };
    const appOriginEvent = { senderFrame: mainFrame, sender: { mainFrame }, returnValue: null as unknown };
    getApiAuth(appOriginEvent);
    expect(appOriginEvent.returnValue).toEqual({ apiBaseUrl: "http://127.0.0.1:19999", apiToken: "tok-xyz" });

    const sidecarMainFrame = { url: "http://127.0.0.1:19999/dashboard" };
    const sameOriginEvent = { senderFrame: sidecarMainFrame, sender: { mainFrame: sidecarMainFrame }, returnValue: null as unknown };
    getApiAuth(sameOriginEvent);
    expect(sameOriginEvent.returnValue).toEqual({ apiBaseUrl: "http://127.0.0.1:19999", apiToken: "tok-xyz" });

    const crossOriginFrame = { url: "https://evil.example/" };
    const crossOriginEvent = {
      senderFrame: crossOriginFrame,
      sender: { mainFrame: crossOriginFrame },
      returnValue: null as unknown,
    };
    getApiAuth(crossOriginEvent);
    expect(crossOriginEvent.returnValue).toEqual({ apiBaseUrl: "", apiToken: "" });

    const subFrame = { url: "app://eve/iframe" };
    const subFrameEvent = { senderFrame: subFrame, sender: { mainFrame }, returnValue: null as unknown };
    getApiAuth(subFrameEvent);
    expect(subFrameEvent.returnValue).toEqual({ apiBaseUrl: "", apiToken: "" });
  });

  it("window_hide_to_tray hides main window and triggers optional callback; window_close always quits", async () => {
    const manager = makeFakeManager();
    const quit = vi.fn();
    const onHideToTray = vi.fn();
    registerIpcHandlers(manager, quit, undefined, onHideToTray);
    expect(handlers.size).toBe(22);

    const hideRes = await handlers.get("window_hide_to_tray")!(trustedEvent());
    expect(hideRes).toEqual({ ok: true });
    expect(manager.hideMain).toHaveBeenCalledTimes(1);
    expect(onHideToTray).toHaveBeenCalledTimes(1);
    expect(quit).not.toHaveBeenCalled();

    const closeRes = await handlers.get("window_close")!(trustedEvent());
    expect(closeRes).toEqual({ ok: true });
    expect(quit).toHaveBeenCalledTimes(1);
  });
});
