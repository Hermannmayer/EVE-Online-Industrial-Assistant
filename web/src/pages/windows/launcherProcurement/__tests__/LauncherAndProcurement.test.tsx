/**
 * LauncherWindow 与 ProcurementWindow 回归测试：
 * 5s / 10s 轮询均受 document.hidden 守卫控制。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render } from "@testing-library/react";

const STABLE_T = (key: string) => key;
vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: STABLE_T,
    i18n: { language: "zh-CN", resolvedLanguage: "zh-CN", changeLanguage: vi.fn(), t: STABLE_T },
  }),
  initReactI18next: { type: "3rdParty", init: () => {} },
  Trans: ({ children }: { children: unknown }) => children,
}));

import { LauncherWindow } from "../launcher/LauncherWindow";
import { ProcurementWindow } from "../procurement/ProcurementWindow";
import { resetShellStore } from "../../../../test/helpers";

describe("LauncherWindow & ProcurementWindow hidden polling guards", () => {
  beforeEach(() => {
    resetShellStore();
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
  });

  it("LauncherWindow 5s 轮询在 document.hidden=true 时跳过请求", async () => {
    vi.useFakeTimers();
    let calls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      if (String(input).includes("/api/industry/launcher")) calls += 1;
      return new Response(JSON.stringify({ plans: [], chars: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<LauncherWindow />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(50);
    });
    expect(calls).toBe(1);

    Object.defineProperty(document, "hidden", { configurable: true, value: true });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5200);
    });
    expect(calls).toBe(1);

    Object.defineProperty(document, "hidden", { configurable: true, value: false });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5200);
    });
    expect(calls).toBe(2);
  });

  it("ProcurementWindow 10s 轮询在 document.hidden=true 时跳过请求", async () => {
    vi.useFakeTimers();
    let calls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      if (String(input).includes("/api/industry/procurement")) calls += 1;
      return new Response(JSON.stringify({ buy_items: [], sell_items: [], blueprints: [], hangars: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<ProcurementWindow />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(50);
    });
    expect(calls).toBe(1);

    Object.defineProperty(document, "hidden", { configurable: true, value: true });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10500);
    });
    expect(calls).toBe(1);

    Object.defineProperty(document, "hidden", { configurable: true, value: false });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10500);
    });
    expect(calls).toBe(2);
  });
});
