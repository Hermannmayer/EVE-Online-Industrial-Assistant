import { describe, expect, it, vi } from "vitest";
import { LifecycleCoordinator, type LifecycleDeps } from "../lifecycle-coordinator";

function makeDeps(overrides: Partial<LifecycleDeps> = {}): LifecycleDeps {
  return {
    prepareQuit: vi.fn(),
    hideMain: vi.fn(),
    destroyAll: vi.fn(),
    destroyTray: vi.fn(),
    unregisterHotkeys: vi.fn(),
    unregisterIpc: vi.fn(),
    isSidecarRunning: vi.fn(() => false),
    stopSidecarGraceful: vi.fn().mockResolvedValue(undefined),
    stopSidecarForce: vi.fn(),
    quitApp: vi.fn(),
    ...overrides,
  };
}

describe("LifecycleCoordinator", () => {
  it("transitions BOOTING -> READY -> HIDDEN_IN_TRAY -> READY -> DRAINING -> TERMINATED", () => {
    const deps = makeDeps();
    const lc = new LifecycleCoordinator(deps);

    expect(lc.getState()).toBe("BOOTING");
    lc.markReady();
    expect(lc.getState()).toBe("READY");
    lc.markHiddenToTray();
    expect(lc.getState()).toBe("HIDDEN_IN_TRAY");
    lc.markRestoredFromTray();
    expect(lc.getState()).toBe("READY");

    lc.requestShutdown("tray_exit");
    expect(lc.getState()).toBe("DRAINING");
    expect(lc.getLastShutdownReason()).toBe("tray_exit");
    expect(deps.prepareQuit).toHaveBeenCalledTimes(1);
    expect(deps.destroyTray).toHaveBeenCalledTimes(1);
    expect(deps.quitApp).toHaveBeenCalledTimes(1);

    lc.handleWillQuit();
    expect(lc.getState()).toBe("TERMINATED");
    expect(deps.unregisterHotkeys).toHaveBeenCalledTimes(1);
    expect(deps.unregisterIpc).toHaveBeenCalledTimes(1);
    expect(deps.stopSidecarForce).toHaveBeenCalledTimes(1);
    expect(deps.destroyAll).toHaveBeenCalledTimes(1);
  });

  it("tracks SIDECAR_CRASHED -> RECOVERING -> READY and ignores transitions during shutdown", () => {
    const deps = makeDeps();
    const lc = new LifecycleCoordinator(deps);
    lc.markReady();
    lc.markSidecarCrashed();
    expect(lc.getState()).toBe("SIDECAR_CRASHED");
    lc.markSidecarRecovering();
    expect(lc.getState()).toBe("RECOVERING");
    lc.markSidecarRecovered();
    expect(lc.getState()).toBe("READY");

    lc.requestShutdown("window_close");
    lc.markReady();
    lc.markHiddenToTray();
    lc.markSidecarCrashed();
    expect(lc.getState()).toBe("DRAINING");
  });

  it("makes requestShutdown and handleWillQuit idempotent", () => {
    const deps = makeDeps();
    const lc = new LifecycleCoordinator(deps);
    lc.markReady();

    lc.requestShutdown("updater_install");
    lc.requestShutdown("tray_exit");
    lc.requestShutdown("window_close");
    expect(lc.getLastShutdownReason()).toBe("updater_install");
    expect(deps.quitApp).toHaveBeenCalledTimes(1);

    lc.handleWillQuit();
    lc.handleWillQuit();
    expect(deps.unregisterHotkeys).toHaveBeenCalledTimes(1);
    expect(deps.stopSidecarForce).toHaveBeenCalledTimes(1);
  });

  it("defers before-quit once to gracefully drain running sidecar", async () => {
    let resolveStop: () => void = () => {};
    const stopPromise = new Promise<void>((resolve) => {
      resolveStop = resolve;
    });
    const deps = makeDeps({
      isSidecarRunning: vi.fn(() => true),
      stopSidecarGraceful: vi.fn(() => stopPromise),
    });
    const lc = new LifecycleCoordinator(deps);
    lc.markReady();

    const event1 = { preventDefault: vi.fn() };
    lc.handleBeforeQuit(event1);
    expect(event1.preventDefault).toHaveBeenCalledTimes(1);
    expect(lc.getState()).toBe("DRAINING");
    expect(deps.hideMain).toHaveBeenCalledTimes(1);
    expect(deps.stopSidecarGraceful).toHaveBeenCalledTimes(1);

    const event2 = { preventDefault: vi.fn() };
    lc.handleBeforeQuit(event2);
    expect(event2.preventDefault).not.toHaveBeenCalled();

    resolveStop();
    await stopPromise;
    await Promise.resolve();
    expect(deps.destroyAll).toHaveBeenCalledTimes(1);
    expect(deps.quitApp).toHaveBeenCalledTimes(1);
  });
});
