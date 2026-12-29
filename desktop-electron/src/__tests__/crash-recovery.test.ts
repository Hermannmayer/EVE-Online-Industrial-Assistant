import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

const { showMessageBox, showItemInFolder, openPath } = vi.hoisted(() => ({
  showMessageBox: vi.fn(),
  showItemInFolder: vi.fn(),
  openPath: vi.fn(),
}));

vi.mock("electron", () => ({
  app: { isPackaged: false, getPath: () => os.tmpdir() },
  dialog: { showMessageBox },
  shell: { showItemInFolder, openPath },
}));

import { redactCrashDetail, showCrashDialogAndRecover, writeSidecarErrorLog } from "../crash-recovery";

describe("crash-recovery", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("redacts user paths, API keys, bearers and b64 secrets", () => {
    const raw =
      "C:\\Users\\Alice\\EVE\\run.py\n/home/bob/app\nkey=sk-secret999\nAuthorization: Bearer tok123\nb64:YWJjZA==";
    const out = redactCrashDetail(raw);
    expect(out).not.toContain("Alice");
    expect(out).not.toContain("bob");
    expect(out).not.toContain("sk-secret999");
    expect(out).not.toContain("tok123");
    expect(out).not.toContain("YWJjZA==");
    expect(out).toContain("<USER>");
    expect(out).toContain("[REDACTED_API_KEY]");
    expect(out).toContain("Bearer [REDACTED]");
    expect(out).toContain("[REDACTED_SECRET]");
  });

  it("writes redacted sidecar_last_error.log and opens log dir on button click", async () => {
    const logPath = writeSidecarErrorLog("fatal sk-leak123");
    expect(path.basename(logPath)).toBe("sidecar_last_error.log");
    const content = fs.readFileSync(logPath, "utf8");
    expect(content).not.toContain("sk-leak123");
    expect(content).toContain("[REDACTED_API_KEY]");

    showMessageBox.mockResolvedValue({ response: 1 });
    await showCrashDialogAndRecover("崩溃", "err");
    expect(openPath).toHaveBeenCalledTimes(1);
  });
});
