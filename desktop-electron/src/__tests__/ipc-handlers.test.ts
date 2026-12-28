import { describe, it, expect, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const ROOT = resolve(__dirname, "..");

describe("Electron shell security invariants (Batch 6 #46/#47)", () => {
  it("enforces sandbox, contextIsolation, nodeIntegration=false in window-manager", () => {
    const src = readFileSync(resolve(ROOT, "window-manager.ts"), "utf-8");
    expect(src).toMatch(/contextIsolation:\s*true/);
    expect(src).toMatch(/nodeIntegration:\s*false/);
    expect(src).toMatch(/sandbox:\s*true/);
    expect(src).toMatch(/setWindowOpenHandler/);
    expect(src).toMatch(/will-navigate/);
  });

  it("restricts open_external_url to http/https protocols in ipc-handlers", () => {
    const src = readFileSync(resolve(ROOT, "ipc-handlers.ts"), "utf-8");
    expect(src).toMatch(/open_external_url/);
    expect(src).toMatch(/https?:/i);
    expect(src).not.toMatch(/shell\.openExternal\s*\(\s*url\s*\)/);
  });

  it("keeps desktop-electron/src/*.ts thin (<= 1000 lines)", () => {
    const files = ["main.ts", "preload.ts", "ipc-handlers.ts", "window-manager.ts", "sidecar.ts"];
    let total = 0;
    for (const f of files) {
      try {
        total += readFileSync(resolve(ROOT, f), "utf-8").split(/\r?\n/).length;
      } catch {
        // 忽略不存在的可选文件
      }
    }
    expect(total).toBeGreaterThan(0);
    expect(total).toBeLessThanOrEqual(1000);
    expect(typeof vi.fn).toBe("function");
  });
});
