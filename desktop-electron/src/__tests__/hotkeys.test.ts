import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { registerMock, unregisterMock, unregisterAllMock } = vi.hoisted(() => ({
  registerMock: vi.fn(),
  unregisterMock: vi.fn(),
  unregisterAllMock: vi.fn(),
}));

vi.mock("electron", () => ({
  globalShortcut: {
    register: registerMock,
    unregister: unregisterMock,
    unregisterAll: unregisterAllMock,
  },
}));

import { DEFAULT_APPRAISAL_HOTKEY, HotkeyManager } from "../hotkeys";

describe("HotkeyManager", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("registers default hotkey and debounces triggers within 500ms", () => {
    let cb: (() => void) | null = null;
    registerMock.mockImplementation((_acc: string, handler: () => void) => {
      cb = handler;
      return true;
    });
    const manager = new HotkeyManager();
    const onTrigger = vi.fn();
    const status = manager.registerAppraisal(DEFAULT_APPRAISAL_HOTKEY, onTrigger);
    expect(status).toEqual({
      accelerator: "CommandOrControl+Shift+E",
      registered: true,
      conflict: false,
    });
    vi.setSystemTime(new Date(1000));
    cb!();
    vi.setSystemTime(new Date(1200));
    cb!();
    expect(onTrigger).toHaveBeenCalledTimes(1);
    vi.setSystemTime(new Date(1600));
    cb!();
    expect(onTrigger).toHaveBeenCalledTimes(2);
  });

  it("marks conflict without throwing when registration fails", () => {
    registerMock.mockReturnValue(false);
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    const manager = new HotkeyManager();
    const status = manager.registerAppraisal("CommandOrControl+Shift+E", vi.fn());
    expect(status).toEqual({
      accelerator: "CommandOrControl+Shift+E",
      registered: false,
      conflict: true,
    });
    warnSpy.mockRestore();
  });

  it("disables hotkey when given empty string and cleans up on unregisterAll", () => {
    registerMock.mockReturnValue(true);
    const manager = new HotkeyManager();
    manager.registerAppraisal("CommandOrControl+Shift+E", vi.fn());
    const disabled = manager.rebindAppraisal("");
    expect(unregisterMock).toHaveBeenCalledWith("CommandOrControl+Shift+E");
    expect(disabled).toEqual({ accelerator: "", registered: false, conflict: false });
    manager.unregisterAll();
    expect(unregisterAllMock).toHaveBeenCalledTimes(1);
  });
});
