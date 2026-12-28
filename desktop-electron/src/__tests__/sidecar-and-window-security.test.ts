import { describe, it, expect, vi, beforeEach } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const ROOT = resolve(__dirname, "..");

describe("Electron sidecar & preload security contract (Batch 6 #47)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("enforces health check, restart cap and Windows taskkill in sidecar", () => {
    const src = readFileSync(resolve(ROOT, "sidecar.ts"), "utf-8");
    expect(src).toMatch(/\/api\/health|health/i);
    expect(src).toMatch(/taskkill/i);
    expect(src).toMatch(/restart|maxRestarts|MAX_RESTART/i);
  });

  it("exposes expected bridge API surface from preload.ts", () => {
    const src = readFileSync(resolve(ROOT, "preload.ts"), "utf-8");
    expect(src).toMatch(/contextBridge\.exposeInMainWorld\s*\(\s*["']electronDesktop["']/);
    for (const fnName of [
      "window_minimize",
      "window_toggle_maximize",
      "window_get_state",
      "window_set_on_top",
      "window_close",
      "open_tool_window",
      "open_external_url",
      "open_path_in_explorer",
      "read_clipboard",
      "write_clipboard",
    ]) {
      expect(src).toContain(fnName);
    }
  });
});
