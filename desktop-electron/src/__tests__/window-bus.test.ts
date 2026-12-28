import { beforeEach, describe, expect, it, vi } from "vitest";

const { syncHandlers, mockHandlers } = vi.hoisted(() => ({
  syncHandlers: new Map<string, (...args: unknown[]) => unknown>(),
  mockHandlers: new Map<string, (...args: unknown[]) => unknown>(),
}));

vi.mock("electron", () => ({
  app: { quit: vi.fn(), isPackaged: false, getPath: vi.fn(() => "/tmp"), getAppPath: vi.fn(() => "/tmp") },
  BrowserWindow: { fromWebContents: vi.fn(() => null) },
  clipboard: { writeText: vi.fn(), readText: vi.fn(() => "") },
  shell: { openExternal: vi.fn(), showItemInFolder: vi.fn(), openPath: vi.fn() },
  ipcMain: {
    on: vi.fn((ch: string, fn: (...args: unknown[]) => unknown) => {
      syncHandlers.set(ch, fn);
    }),
    removeAllListeners: vi.fn((ch?: string) => {
      if (ch) syncHandlers.delete(ch);
      else syncHandlers.clear();
    }),
    handle: vi.fn((ch: string, fn: (...args: unknown[]) => unknown) => {
      mockHandlers.set(ch, fn);
    }),
    removeHandler: vi.fn((ch: string) => {
      mockHandlers.delete(ch);
    }),
  },
}));

import { registerIpcHandlers, unregisterIpcHandlers } from "../ipc-handlers";

describe("window bus IPC security & broadcast", () => {
  beforeEach(() => {
    syncHandlers.clear();
    mockHandlers.clear();
  });

  it("allows get_open_tool_windows and window_bus_emit only for trusted main frame", () => {
    const broadcastEvent = vi.fn();
    const getOpenToolKeys = vi.fn(() => ["ai-assistant"]);
    const manager = {
      getApiAuth: vi.fn(() => ({ apiBaseUrl: "http://127.0.0.1:19999", apiToken: "tok" })),
      getPageOrigin: vi.fn(() => "app://eve"),
      broadcastEvent,
      getOpenToolKeys,
    } as unknown as Parameters<typeof registerIpcHandlers>[0];

    registerIpcHandlers(manager, vi.fn());
    const getOpen = syncHandlers.get("get_open_tool_windows")!;
    const emit = syncHandlers.get("window_bus_emit")!;

    const trustedFrame = { url: "app://eve/window/ai" };
    const trustedSender = { mainFrame: trustedFrame };
    const trustedEvent = { senderFrame: trustedFrame, sender: trustedSender, returnValue: null as unknown };
    getOpen(trustedEvent);
    expect(trustedEvent.returnValue).toEqual(["ai-assistant"]);

    emit(trustedEvent, "ai_bridge", { id: "1", msg: { type: "ai_session_sync" } });
    expect(broadcastEvent).toHaveBeenCalledWith(
      "ai_bridge",
      { id: "1", msg: { type: "ai_session_sync" } },
      trustedSender,
    );

    broadcastEvent.mockClear();
    const untrustedFrame = { url: "https://evil.example/" };
    const untrustedEvent = { senderFrame: untrustedFrame, sender: { mainFrame: untrustedFrame }, returnValue: null as unknown };
    getOpen(untrustedEvent);
    expect(untrustedEvent.returnValue).toEqual([]);
    emit(untrustedEvent, "ai_bridge", { hacked: true });
    expect(broadcastEvent).not.toHaveBeenCalled();

    const subFrame = { url: "app://eve/iframe" };
    const subEvent = { senderFrame: subFrame, sender: trustedSender, returnValue: null as unknown };
    getOpen(subEvent);
    expect(subEvent.returnValue).toEqual([]);
    emit(subEvent, "ai_bridge", { sub: true });
    expect(broadcastEvent).not.toHaveBeenCalled();

    unregisterIpcHandlers();
    expect(syncHandlers.has("get_open_tool_windows")).toBe(false);
    expect(syncHandlers.has("window_bus_emit")).toBe(false);
  });
});
