/**
 * useTradePage 回归测试：跨区排名请求、方向交换作废旧结果与加入购物车载荷。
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

import { useTradePage } from "../hooks/useTradePage";
import { resetShellStore } from "../../../test/helpers";

describe("useTradePage", () => {
  beforeEach(() => {
    resetShellStore();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("执行跨区排行后交换方向会互换起终点与买卖盘并作废旧结果", async () => {
    const cartBodies: Array<Record<string, unknown>> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/commerce/trade/market-tree")) {
        return new Response(JSON.stringify({ items: [], categories: [{ id: 0, name: "All" }] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/commerce/trade/cart/items") && init?.method === "POST") {
        cartBodies.push(JSON.parse(String(init.body || "{}")));
        return new Response(
          JSON.stringify({ ok: true, summary: { count: 1, amount: 100, volume: 1, profit: 50 } }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/api/commerce/trade/cart")) {
        return new Response(JSON.stringify({ summary: { count: 0, amount: 0, volume: 0, profit: 0 } }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/commerce/trade/rank")) {
        return new Response(
          JSON.stringify({
            items: [{ type_id: 34, z: "Tritanium", pa: 4, pb: 6, spread: 2, margin_pct: 50, v: 0.01, va: 100, vb: 100 }],
            total_raw: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() => useTradePage());

    act(() => {
      result.current.handleRunRank();
    });

    await waitFor(() => {
      expect(result.current.hasCalculated).toBe(true);
      expect(result.current.visibleRows).toHaveLength(1);
    });

    await act(async () => {
      await result.current.addToCart(result.current.visibleRows[0]);
    });
    expect(cartBodies[0]).toMatchObject({
      type_id: 34,
      src_region: "Jita",
      dst_region: "Amarr",
      from_mode: "sell",
      to_mode: "buy",
    });

    act(() => {
      result.current.handleSwapDirection();
    });
    expect(result.current.srcRegion).toBe("Amarr");
    expect(result.current.dstRegion).toBe("Jita");
    expect(result.current.fromSide).toBe("buy");
    expect(result.current.toSide).toBe("sell");
    expect(result.current.hasCalculated).toBe(false);
    expect(result.current.visibleRows).toHaveLength(0);
  });
});
