import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { handleMock, registerSchemesMock } = vi.hoisted(() => ({
  handleMock: vi.fn(),
  registerSchemesMock: vi.fn(),
}));

vi.mock("electron", () => ({
  protocol: {
    registerSchemesAsPrivileged: registerSchemesMock,
    handle: handleMock,
  },
}));

import {
  APP_ORIGIN,
  APP_SCHEME,
  readThemeStyle,
  registerAppProtocol,
  registerAppScheme,
  renderThemedIndexHtml,
  resolveDistFile,
} from "../app-protocol";

describe("app-protocol security, SPA fallback, theme injection and icon cache", () => {
  let tmpDir: string;
  let distDir: string;
  let userDataDir: string;
  let origFetch: typeof globalThis.fetch;

  beforeEach(() => {
    vi.clearAllMocks();
    origFetch = globalThis.fetch;
    tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "eve-proto-test-"));
    distDir = path.join(tmpDir, "dist");
    userDataDir = path.join(tmpDir, "userData");
    fs.mkdirSync(path.join(distDir, "assets"), { recursive: true });
    fs.mkdirSync(path.join(userDataDir, "data", "caches", "icons"), { recursive: true });
    fs.writeFileSync(
      path.join(distDir, "index.html"),
      '<!doctype html><html data-theme="rhine-lab-dark" data-accent="orange"><head></head><body>app</body></html>',
      "utf-8",
    );
    fs.writeFileSync(path.join(distDir, "assets", "main.js"), "console.log(1);", "utf-8");
    fs.writeFileSync(path.join(tmpDir, "secret.txt"), "top-secret", "utf-8");
  });

  afterEach(() => {
    globalThis.fetch = origFetch;
    fs.rmSync(tmpDir, { recursive: true, force: true });
  });

  it("registers app scheme as standard/secure/fetch-enabled", () => {
    registerAppScheme();
    expect(registerSchemesMock).toHaveBeenCalledTimes(1);
    const args = registerSchemesMock.mock.calls[0][0] as Array<{ scheme: string; privileges: Record<string, boolean> }>;
    expect(args[0].scheme).toBe(APP_SCHEME);
    expect(args[0].privileges.standard).toBe(true);
    expect(args[0].privileges.secure).toBe(true);
    expect(args[0].privileges.supportFetchAPI).toBe(true);
  });

  it("blocks path traversal and handles SPA fallback vs missing assets", () => {
    expect(resolveDistFile(distDir, "/../secret.txt")).toBeNull();
    expect(resolveDistFile(distDir, "/%2e%2e/secret.txt")).toBeNull();
    expect(resolveDistFile(distDir, "/api/system/settings")).toBeNull();
    expect(resolveDistFile(distDir, "/assets/missing.js")).toBeNull();

    const asset = resolveDistFile(distDir, "/assets/main.js");
    expect(asset?.isIndex).toBe(false);
    expect(asset?.file).toBe(path.join(distDir, "assets", "main.js"));

    const spa = resolveDistFile(distDir, "/industry/plans");
    expect(spa?.isIndex).toBe(true);
    expect(spa?.file).toBe(path.join(distDir, "index.html"));
  });

  it("injects persisted light theme and accent into index.html", () => {
    fs.writeFileSync(
      path.join(userDataDir, "data", "settings.json"),
      JSON.stringify({ theme: "rhine-lab-light", rhine: { accent: "blue" } }),
      "utf-8",
    );
    const html = renderThemedIndexHtml(path.join(distDir, "index.html"), userDataDir);
    expect(html).toContain('data-theme="rhine-lab-light"');
    expect(html).toContain('data-accent="blue"');
    expect(html).toContain("#f3f0e8");
  });

  it("serves cached icons directly from disk and falls back to sidecar when absent", async () => {
    const iconBytes = Buffer.from([137, 80, 78, 71]);
    fs.writeFileSync(path.join(userDataDir, "data", "caches", "icons", "34.png"), iconBytes);

    const fetchSpy = vi.fn().mockResolvedValue(new Response(Buffer.from([1, 2, 3]), { status: 200 }));
    globalThis.fetch = fetchSpy as unknown as typeof globalThis.fetch;

    registerAppProtocol(distDir, userDataDir, () => "http://127.0.0.1:19999");
    const handler = handleMock.mock.calls[0][1] as (req: Request) => Promise<Response>;

    const hitResp = await handler(new Request(`${APP_ORIGIN}/api/icons/34.png`));
    expect(hitResp.status).toBe(200);
    expect(hitResp.headers.get("Content-Type")).toBe("image/png");
    expect(fetchSpy).not.toHaveBeenCalled();

    const missResp = await handler(new Request(`${APP_ORIGIN}/api/icons/99999.png`));
    expect(missResp.status).toBe(200);
    expect(fetchSpy).toHaveBeenCalledWith("http://127.0.0.1:19999/api/icons/99999.png");

    const apiResp = await handler(new Request(`${APP_ORIGIN}/api/system/settings`));
    expect(apiResp.status).toBe(404);
  });

  it("serves static assets and themed index.html asynchronously via protocol handler", async () => {
    fs.writeFileSync(
      path.join(userDataDir, "data", "settings.json"),
      JSON.stringify({ theme: "rhine-lab-light", rhine: { accent: "green" } }),
      "utf-8",
    );
    registerAppProtocol(distDir, userDataDir, () => "");
    const handler = handleMock.mock.calls[0][1] as (req: Request) => Promise<Response>;

    const jsResp = await handler(new Request(`${APP_ORIGIN}/assets/main.js`));
    expect(jsResp.status).toBe(200);
    expect(jsResp.headers.get("Content-Type")).toContain("text/javascript");
    expect(await jsResp.text()).toBe("console.log(1);");

    const htmlResp = await handler(new Request(`${APP_ORIGIN}/`));
    expect(htmlResp.status).toBe(200);
    expect(htmlResp.headers.get("Content-Type")).toContain("text/html");
    const html = await htmlResp.text();
    expect(html).toContain('data-theme="rhine-lab-light"');
    expect(html).toContain('data-accent="green"');
  });

  it("caches readThemeStyle and refreshes when settings.json mtime changes", () => {
    const settingsPath = path.join(userDataDir, "data", "settings.json");
    fs.writeFileSync(settingsPath, JSON.stringify({ theme: "rhine-lab-dark", rhine: { accent: "orange" } }), "utf-8");
    const first = readThemeStyle(userDataDir);
    const second = readThemeStyle(userDataDir);
    expect(first).toEqual({ themeId: "rhine-lab-dark", accent: "orange", bg: "#0d1015" });
    expect(second).toBe(first);

    fs.writeFileSync(settingsPath, JSON.stringify({ theme: "rhine-lab-light", rhine: { accent: "crimson" } }), "utf-8");
    const nextTime = new Date(Date.now() + 5000);
    fs.utimesSync(settingsPath, nextTime, nextTime);
    const refreshed = readThemeStyle(userDataDir);
    expect(refreshed).toEqual({ themeId: "rhine-lab-light", accent: "crimson", bg: "#f3f0e8" });
  });
});
