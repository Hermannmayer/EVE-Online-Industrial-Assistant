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

const VALID_SQLITE_BYTES = Buffer.concat([Buffer.from("SQLite format 3\0", "ascii"), Buffer.from("legacy-db-payload")]);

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
    fs.writeFileSync(path.join(legacyAppDir, "database", "user.db"), VALID_SQLITE_BYTES);
    fs.writeFileSync(path.join(legacyAppDir, "database", "user.db-wal"), "wal-data");
    fs.writeFileSync(path.join(legacyAppDir, "database", "user.db-shm"), "shm-data");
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

    expect(fs.readFileSync(path.join(userDataDir, "database", "user.db")).equals(VALID_SQLITE_BYTES)).toBe(true);
    expect(fs.readFileSync(path.join(userDataDir, "database", "user.db-wal"), "utf-8")).toBe("wal-data");
    expect(fs.readFileSync(path.join(userDataDir, "database", "user.db-shm"), "utf-8")).toBe("shm-data");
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

  it("skips symlink entries during atomic legacy migration and writes .legacy-migrated marker", async () => {
    const legacyAppDir = path.join(tmpDir, "resources", "backend", "app");
    const userDataDir = path.join(tmpDir, "userData");
    const externalSecret = path.join(tmpDir, "secret.txt");
    fs.writeFileSync(externalSecret, "do-not-copy");
    fs.mkdirSync(path.join(legacyAppDir, "database"), { recursive: true });
    fs.mkdirSync(path.join(legacyAppDir, "data"), { recursive: true });
    fs.writeFileSync(path.join(legacyAppDir, "database", "user.db"), VALID_SQLITE_BYTES);
    try {
      fs.symlinkSync(externalSecret, path.join(legacyAppDir, "data", "leak.txt"));
    } catch {
      // 无符号链接权限时仅验证原子迁移与 marker
    }

    const child = makeFakeChild();
    spawnMock.mockImplementation(() => {
      setTimeout(() => child.stdout.emit("data", '{"ready":true,"port":18769}\n'), 5);
      return child;
    });
    const sidecar = new Sidecar();
    await sidecar.start();
    expect(fs.existsSync(path.join(userDataDir, ".legacy-migrated"))).toBe(true);
    expect(fs.existsSync(path.join(userDataDir, ".migrate-tmp"))).toBe(false);
    expect(fs.existsSync(path.join(userDataDir, "data", "leak.txt"))).toBe(false);
    expect(fs.readFileSync(path.join(userDataDir, "database", "user.db")).equals(VALID_SQLITE_BYTES)).toBe(true);
    sidecar.stop();
  });

  it("rejects corrupted legacy user.db without SQLite magic header and blocks startup", async () => {
    const legacyAppDir = path.join(tmpDir, "resources", "backend", "app");
    const userDataDir = path.join(tmpDir, "userData");
    fs.mkdirSync(path.join(legacyAppDir, "database"), { recursive: true });
    fs.writeFileSync(path.join(legacyAppDir, "database", "user.db"), "not-a-sqlite-file");

    const sidecar = new Sidecar();
    await expect(sidecar.start()).rejects.toThrow("SQLite");
    expect(spawnMock).not.toHaveBeenCalled();
    expect(fs.existsSync(path.join(userDataDir, ".legacy-migrated"))).toBe(false);
    expect(fs.existsSync(path.join(userDataDir, "database", "user.db"))).toBe(false);
  });

  it("rolls back committed database directory when data switch fails and rethrows", async () => {
    const legacyAppDir = path.join(tmpDir, "resources", "backend", "app");
    const userDataDir = path.join(tmpDir, "userData");
    fs.mkdirSync(path.join(legacyAppDir, "database"), { recursive: true });
    fs.mkdirSync(path.join(legacyAppDir, "data"), { recursive: true });
    fs.writeFileSync(path.join(legacyAppDir, "database", "user.db"), VALID_SQLITE_BYTES);
    fs.writeFileSync(path.join(legacyAppDir, "data", "settings.json"), '{"hub":"Jita"}');

    const origRename = fs.promises.rename.bind(fs.promises);
    const renameSpy = vi.spyOn(fs.promises, "rename").mockImplementation(async (oldPath, newPath) => {
      if (String(newPath).endsWith(path.sep + "data")) {
        throw new Error("simulated data rename failure");
      }
      return origRename(oldPath, newPath);
    });

    const sidecar = new Sidecar();
    try {
      await expect(sidecar.start()).rejects.toThrow("simulated data rename failure");
    } finally {
      renameSpy.mockRestore();
    }
    expect(spawnMock).not.toHaveBeenCalled();
    expect(fs.existsSync(path.join(userDataDir, "database"))).toBe(false);
    expect(fs.existsSync(path.join(userDataDir, ".legacy-migrated"))).toBe(false);
    expect(fs.existsSync(path.join(userDataDir, ".migrate-tmp"))).toBe(false);
  });

  it("aborts spawn when stop() is called while awaiting command preparation", async () => {
    const legacyAppDir = path.join(tmpDir, "resources", "backend", "app");
    fs.mkdirSync(path.join(legacyAppDir, "database"), { recursive: true });
    fs.writeFileSync(path.join(legacyAppDir, "database", "user.db"), VALID_SQLITE_BYTES);

    const sidecar = new Sidecar();
    const startPromise = sidecar.start();
    sidecar.stop();
    await expect(startPromise).rejects.toThrow("Sidecar 启动已取消");
    expect(spawnMock).not.toHaveBeenCalled();
    expect(sidecar.running).toBe(false);
  });

  it("reports running based on exitCode/signalCode rather than killed flag", async () => {
    const child = makeFakeChild();
    spawnMock.mockImplementation(() => {
      setTimeout(() => child.stdout.emit("data", '{"ready":true,"port":18770}\n'), 5);
      return child;
    });
    const sidecar = new Sidecar();
    await sidecar.start();
    expect(sidecar.running).toBe(true);
    child.killed = true;
    expect(sidecar.running).toBe(true);
    child.exitCode = 0;
    expect(sidecar.running).toBe(false);
    sidecar.stop();
  });
});
