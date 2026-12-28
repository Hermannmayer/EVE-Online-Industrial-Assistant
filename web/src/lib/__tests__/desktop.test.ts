import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  copyToClipboard,
  dispatchAskAiFromToolWindow,
  formatBlueprintGameName,
  getApiBaseUrl,
  getApiToken,
  isDesktopEnv,
  openToolWindow,
} from "../desktop";

describe("desktop bridge utilities", () => {
  beforeEach(() => {
    delete (window as unknown as Record<string, unknown>).electronDesktop;
    delete (window as unknown as Record<string, unknown>).electronEnv;
    window.localStorage.clear();
  });

  it("detects desktop environment and strips trailing slashes from apiBaseUrl", () => {
    expect(isDesktopEnv()).toBe(false);
    expect(getApiBaseUrl()).toBe("");
    expect(getApiToken()).toBe("");

    window.electronDesktop = { apiBaseUrl: "http://127.0.0.1:9000///", apiToken: "secret" };
    expect(isDesktopEnv()).toBe(true);
    expect(getApiBaseUrl()).toBe("http://127.0.0.1:9000");
    expect(getApiToken()).toBe("secret");
  });

  it("routes openToolWindow to Electron IPC or window.open fallback", async () => {
    const ipcOpen = vi.fn().mockResolvedValue({ ok: true });
    window.electronDesktop = { open_tool_window: ipcOpen };
    await openToolWindow("cart", "/window/trade-cart", "Cart", 800, 600, true);
    expect(ipcOpen).toHaveBeenCalledWith("cart", "/window/trade-cart", "Cart", 800, 600, true);

    delete window.electronDesktop;
    const winOpen = vi.spyOn(window, "open").mockImplementation(() => null);
    document.documentElement.setAttribute("data-theme", "rhine-dark");
    await openToolWindow("cart", "/window/trade-cart", "Cart", 800, 600, true);
    expect(winOpen).toHaveBeenCalledWith(
      expect.stringContaining("/window/trade-cart?_theme=rhine-dark"),
      "eve_tool_cart",
      expect.stringContaining("width=800")
    );
  });

  it("falls back through desktop IPC -> navigator.clipboard -> execCommand", async () => {
    const ipcWrite = vi.fn().mockResolvedValue({ ok: true });
    window.electronDesktop = { write_clipboard: ipcWrite };
    expect(await copyToClipboard("hello")).toBe(true);
    expect(ipcWrite).toHaveBeenCalledWith("hello");

    delete window.electronDesktop;
    const navWrite = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
    expect(await copyToClipboard("world")).toBe(true);
    expect(navWrite).toHaveBeenCalledWith("world");

    navWrite.mockRejectedValueOnce(new Error("denied"));
    const execSpy = vi.fn().mockReturnValue(true);
    Object.defineProperty(document, "execCommand", { configurable: true, value: execSpy });
    expect(await copyToClipboard("fallback")).toBe(true);
    expect(execSpy).toHaveBeenCalledWith("copy");
  });

  it("formats blueprint game names and stores ask-ai bridge payload", () => {
    expect(formatBlueprintGameName("加达里中型扩展器蓝图 II")).toBe("加达里中型扩展器 II 蓝图");
    expect(formatBlueprintGameName("中型改装件蓝图 S")).toBe("中型改装件 S 蓝图");
    expect(formatBlueprintGameName("普通蓝图")).toBe("普通蓝图");

    dispatchAskAiFromToolWindow("  analyze jita  ");
    const saved = JSON.parse(window.localStorage.getItem("eve_ask_ai_bridge") || "{}");
    expect(saved.prompt).toBe("analyze jita");
    expect(typeof saved.ts).toBe("number");
  });
});
