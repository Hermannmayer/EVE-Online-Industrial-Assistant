/**
 * TradeCartWindow 回归测试：EN/ZH 语言持久化、verifyGroupDepth 大数量 qty=2500 不截断、
 * 清仓 needs_reauth 提示与写失败 toast。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { TradeCartWindow } from "../TradeCartWindow";
import { useShellStore } from "../../../../stores/useShellStore";
import { resetShellStore } from "../../../../test/helpers";

const SAMPLE_CART = {
  groups: [
    {
      key: "g1",
      label: "Jita → Amarr",
      rows: [
        {
          group_index: 0,
          row_index: 0,
          type_id: 34,
          name: "三钛合金",
          en_name: "Tritanium",
          from_hub: "Jita",
          to_hub: "Amarr",
          to_mode: "sell",
          list_type: "hauling_buy",
          price_a: 5.123,
          target_price: 5.123,
          volume: 0.01,
          qty: 2500,
          spread: 1.0,
          net_profit: 1.0,
          jumps: 10,
          checked: false,
          purchased: false,
        },
      ],
    },
  ],
  summary: { count: 1, amount: 12807, volume: 25, profit: 2500 },
};

describe("TradeCartWindow", () => {
  beforeEach(() => {
    resetShellStore();
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("EN/ZH 复制语言持久化，且 verifyGroupDepth 传递完整 target_qty=2500 不截断", async () => {
    const captured: { depth?: Record<string, unknown> } = {};
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/commerce/hauling/verify-depth")) {
        captured.depth = JSON.parse(String(init?.body || "{}"));
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/commerce/trade/cart")) {
        return new Response(JSON.stringify(SAMPLE_CART), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<TradeCartWindow />);
    expect(await screen.findByText("三钛合金")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /ZH|中文客户端|Chinese client/ }));
    expect(window.localStorage.getItem("eve_trade_copy_lang")).toBe("ZH");

    fireEvent.click(screen.getByRole("button", { name: "核验实盘深度" }));
    await waitFor(() => {
      expect(captured.depth?.target_qty).toBe(2500);
    });
  });

  it("蹲站·挂卖/清仓标签下 needs_reauth 展示降级授权提示", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/commerce/trade/liquidation")) {
        return new Response(
          JSON.stringify({
            character_name: "Pilot",
            needs_reauth: true,
            source: "empty",
            kpi: {
              period_days: 30,
              realized_net_profit: 0,
              avg_roi_pct: 0,
              relist_fee_to_gross_pct: 0,
              over_competitive_warning: false,
            },
            items: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ groups: [], summary: { count: 0, amount: 0, volume: 0, profit: 0 } }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<TradeCartWindow />);
    fireEvent.click(screen.getByRole("button", { name: "蹲站·挂卖/清仓" }));

    expect(await screen.findByText(/当前角色未授权订单\/钱包读取/)).toBeInTheDocument();
  });

  it("清空本组接口失败时弹出 error toast", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (String(input).includes("/api/commerce/trade/cart/scope") && init?.method === "DELETE") {
        return new Response("server error", { status: 500 });
      }
      return new Response(JSON.stringify(SAMPLE_CART), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<TradeCartWindow />);
    fireEvent.click(await screen.findByRole("button", { name: "清空本组" }));

    await waitFor(() => {
      expect(useShellStore.getState().toasts.some((t) => t.title === "清空本组失败" && t.level === "error")).toBe(true);
    });
  });
});
