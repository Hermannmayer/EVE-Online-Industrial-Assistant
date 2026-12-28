/**
 * useIndustryPlans 与 useIndustryPriceSettings 回归测试：
 * 兼容 { items } 与裸数组、document.hidden 跳过 30s 轮询、价格策略范围钳制与 recalculate: true。
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";

const STABLE_T = (key: string) => key;
vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: STABLE_T,
    i18n: { language: "zh-CN", resolvedLanguage: "zh-CN", changeLanguage: vi.fn(), t: STABLE_T },
  }),
  initReactI18next: { type: "3rdParty", init: () => {} },
  Trans: ({ children }: { children: unknown }) => children,
}));

import { useIndustryPlans } from "../useIndustryPlans";
import { useIndustryPriceSettings } from "../useIndustryPriceSettings";
import { useShellStore } from "../../../../stores/useShellStore";
import { resetShellStore } from "../../../../test/helpers";

describe("useIndustryPlans", () => {
  beforeEach(() => {
    resetShellStore();
    useShellStore.setState({ activeNav: "industry" });
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
  });

  it("兼容裸数组响应并在 document.hidden 时跳过 30s 轮询", async () => {
    vi.useFakeTimers();
    let planCalls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/industry/plans") && !url.includes("blueprint-audit") && !url.includes("slot-summary")) {
        planCalls += 1;
        return new Response(
          JSON.stringify([{ id: 101, product_name: "Rifter", runs: 2, status: "pending" }]),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const pushToast = vi.fn();
    const { result } = renderHook(() => useIndustryPlans(pushToast));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(50);
    });
    expect(planCalls).toBe(1);
    expect(result.current.plans).toHaveLength(1);
    expect(result.current.plans[0].product_name).toBe("Rifter");

    Object.defineProperty(document, "hidden", { configurable: true, value: true });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(31000);
    });
    expect(planCalls).toBe(1);

    Object.defineProperty(document, "hidden", { configurable: true, value: false });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(31000);
    });
    expect(planCalls).toBe(2);
  });
});

describe("useIndustryPriceSettings", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("保存策略弹窗时对越界参数钳制并携带 recalculate: true", async () => {
    let savedPayload: Record<string, unknown> | null = null;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/industry/price-settings") && init?.method === "PATCH") {
        savedPayload = JSON.parse(String(init.body || "{}"));
        return new Response(JSON.stringify({ ok: true, recalculated: 3 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(
        JSON.stringify({ mat_hub: "Jita", mat_price_type: "sell", mat_mult: 1, prod_hub: "Jita", prod_price_type: "sell", prod_mult: 1 }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    const pushToast = vi.fn();
    const loadPlans = vi.fn();
    const loadGantt = vi.fn();
    const { result } = renderHook(() =>
      useIndustryPriceSettings({ pushToast, loadPlans, loadGantt, view: "data" })
    );

    await waitFor(() => {
      expect(result.current.priceSettings.mat_hub).toBe("Jita");
    });

    act(() => {
      result.current.openStrategyDialog();
      result.current.setStrategyDraft((d) => ({
        ...d,
        mat_mult: "-5",
        buy_order_broker_pct: "99",
        min_buy_net_save_pct: "80",
        target_child_hours: "9999",
      }));
    });

    await act(async () => {
      await result.current.handleSaveStrategyDialog();
    });

    expect(savedPayload).not.toBeNull();
    const p = savedPayload as unknown as Record<string, unknown>;
    expect(p.recalculate).toBe(true);
    expect(p.mat_mult).toBe(0.01);
    expect(p.buy_order_broker_pct).toBe(10);
    expect(p.min_buy_net_save_pct).toBe(50);
    expect(p.target_child_hours).toBe(720);
  });
});
