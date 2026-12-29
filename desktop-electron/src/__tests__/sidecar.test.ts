import { EventEmitter } from "node:events";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { spawnMock, spawnSyncMock, appMock, showErrorBoxMock } = vi.hoisted(() => ({
  spawnMock: vi.fn(),
  spawnSyncMock: vi.fn(),
  appMock: {
    isPackaged: true,
    getPath: vi.fn(() => "/tmp/user-data"),
  },
  showErrorBoxMock: vi.fn(),
}));

vi.mock("node:child_process", () => ({
  spawn: spawnMock,
  spawnSync: spawnSyncMock,
}));

vi.mock("electron", () => ({
  app: appMock,
  dialog: { showErrorBox: showErrorBoxMock },
}));

vi.mock("../crash-recovery", () => ({
  showCrashDialogAndRecover: vi.fn().mockResolvedValue(undefined),
  writeSidecarErrorLog: vi.fn(() => "/tmp/mock-sidecar-error.log"),
}));

import { Sidecar } from "../sidecar";

function makeFakeChild() {
  const stdout = new EventEmitter() as EventEmitter & { setEncoding: (enc: string) => void };
  const stderr = new EventEmitter() as EventEmitter & { setEncoding: (enc: string) => void };
  stdout.setEncoding = vi.fn();
  stderr.setEncoding = vi.fn();
  const child = new EventEmitter() as EventEmitter & {
    pid: number;
    stdout: typeof stdout;
    stderr: typeof stderr;
    killed: boolean;
    exitCode: number | null;
    signalCode: string | null;
    kill: () => boolean;
  };
  child.pid = 4242;
  child.stdout = stdout;
  child.stderr = stderr;
  child.killed = false;
  child.exitCode = null;
  child.signalCode = null;
  child.kill = vi.fn(() => {
    child.killed = true;
    return true;
  });
  return child;
}

describe("Sidecar packaged app root, legacy migration, and health polling", () => {
  let tmpDir: string;
  let origResourcesPath: string;
  let origFetch: typeof globalThis.fetch;

  beforeEach(() => {
    vi.clearAllMocks();
    tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "eve-sidecar-test-"));
    origResourcesPath = (process as unknown as { resourcesPath: string }).resourcesPath;
    origFetch = globalThis.fetch;
    (process as unknown as { resourcesPath: string }).resourcesPath = path.join(tmpDir, "resources");
    appMock.isPackaged = true;
    appMock.getPath.mockReturnValue(path.join(tmpDir, "userData"));
  });

  afterEach(() => {
    (process as unknown as { resourcesPath: string }).resourcesPath = origResourcesPath;
    globalThis.fetch = origFetch;
    fs.rmSync(tmpDir, { recursive: true, force: true });
  });

  it("sets EVE_ASSISTANT_APP_ROOT to userData and migrates legacy database/data when target user.db is absent", async () => {
    const legacyAppDir = path.join(tmpDir, "resources", "backend", "app");
    const userDataDir = path.join(tmpDir, "userData");
    fs.mkdirSync(path.join(legacyAppDir, "database"), { recursive: true });
    fs.mkdirSync(path.join(legacyAppDir, "data"), { recursive: true });
    fs.writeFileSync(path.join(legacyAppDir, "database", "user.db"), "legacy-db");
    fs.writeFileSync(path.join(legacyAppDir, "data", "settings.json"), '{"hub":"Jita"}');

    const child = makeFakeChild();
    spawnMock.mockImplementation(() => {
      setTimeout(() => child.stdout.emit("data", '{"ready":true,"port":18765}\n'), 5);
      return child;
    });
    globalThis.fetch = vi.fn().mockResolvedValue({
      status: 200,
      text: async () => '{"ok":true}',
    }) as unknown as typeof globalThis.fetch;

    const sidecar = new Sidecar();
    const info = await sidecar.start();

    expect(info.port).toBe(18765);
    expect(info.url).toBe("http://127.0.0.1:18765");
    expect(spawnMock).toHaveBeenCalledTimes(1);
    const spawnOpts = spawnMock.mock.calls[0][2] as { env: Record<string, string> };
    expect(spawnOpts.env.EVE_ASSISTANT_APP_ROOT).toBe(userDataDir);

    expect(fs.readFileSync(path.join(userDataDir, "database", "user.db"), "utf-8")).toBe("legacy-db");
    expect(fs.readFileSync(path.join(userDataDir, "data", "settings.json"), "utf-8")).toBe('{"hub":"Jita"}');
    sidecar.stop();
  });

  it("never overwrites existing userData/database/user.db during migration", async () => {
    const legacyAppDir = path.join(tmpDir, "resources", "backend", "app");
    const userDataDir = path.join(tmpDir, "userData");
    fs.mkdirSync(path.join(legacyAppDir, "database"), { recursive: true });
    fs.mkdirSync(path.join(userDataDir, "database"), { recursive: true });
    fs.writeFileSync(path.join(legacyAppDir, "database", "user.db"), "old-db");
    fs.writeFileSync(path.join(userDataDir, "database", "user.db"), "new-db");

    const child = makeFakeChild();
    spawnMock.mockImplementation(() => {
      setTimeout(() => child.stdout.emit("data", '{"ready":true,"port":18766}\n'), 5);
      return child;
    });
    globalThis.fetch = vi.fn().mockResolvedValue({
      status: 200,
      text: async () => '{"ok":true}',
    }) as unknown as typeof globalThis.fetch;

    const sidecar = new Sidecar();
    await sidecar.start();
    expect(fs.readFileSync(path.join(userDataDir, "database", "user.db"), "utf-8")).toBe("new-db");
    sidecar.stop();
  });

  it("fails startup when sidecar exits unexpectedly before announcing ready", async () => {
    const child = makeFakeChild();
    spawnMock.mockImplementation(() => {
      setTimeout(() => {
        child.stderr.emit("data", "boom error");
        child.emit("exit", 1, null);
      }, 5);
      return child;
    });

    const sidecar = new Sidecar();
    await expect(sidecar.start()).rejects.toThrow("boom error");
  });

  it("stopGraceful posts shutdown with token and skips forced kill when process exits cleanly", async () => {
    const child = makeFakeChild();
    spawnMock.mockImplementation(() => {
      setTimeout(() => child.stdout.emit("data", '{"ready":true,"port":18767}\n'), 5);
      return child;
    });
    const fetchSpy = vi.fn().mockImplementation(async () => {
      setTimeout(() => {
        child.exitCode = 0;
        child.emit("exit", 0, null);
      }, 5);
      return new Response('{"ok":true}', { status: 200 });
    });
    globalThis.fetch = fetchSpy as unknown as typeof globalThis.fetch;

    const sidecar = new Sidecar();
    const info = await sidecar.start();
    await sidecar.stopGraceful(500);

    expect(fetchSpy).toHaveBeenCalledWith(
      "http://127.0.0.1:18767/api/system/shutdown",
      expect.objectContaining({
        method: "POST",
        headers: { "X-App-Token": info.token },
      }),
    );
    expect(spawnSyncMock).not.toHaveBeenCalled();
    expect(child.kill).not.toHaveBeenCalled();
  });

  it("stopGraceful falls back to forced termination when child does not exit before timeout", async () => {
    const child = makeFakeChild();
    spawnMock.mockImplementation(() => {
      setTimeout(() => child.stdout.emit("data", '{"ready":true,"port":18768}\n'), 5);
      return child;
    });
    globalThis.fetch = vi.fn().mockResolvedValue(new Response('{"ok":true}', { status: 200 })) as unknown as typeof globalThis.fetch;

    const sidecar = new Sidecar();
    await sidecar.start();
    await sidecar.stopGraceful(50);

    if (process.platform === "win32") {
      expect(spawnSyncMock).toHaveBeenCalledWith("taskkill", ["/pid", "4242", "/T", "/F"], { windowsHide: true });
    } else {
      expect(child.kill).toHaveBeenCalledWith("SIGTERM");
    }
  });
});
