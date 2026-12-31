/**
 * OrderbookDrawer 回归测试：实时盘口加载、切换标的竞态取消、近 60 分钟活跃挂单高亮与推荐价复制。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { OrderbookDrawer } from "../components/OrderbookDrawer";
import type { StationTradingRow } from "../types";
import { resetShellStore } from "../../../test/helpers";

const SAMPLE_ROW_A = {
  type_id: 34,
  name: "Tritanium",
  zh_name: "三钛合金",
  en_name: "Tritanium",
  volume: 0.01,
  suggested_qty: 1000,
  rec_buy_price: 4.5,
  rec_sell_price: 5.2,
  unit_net_profit: 0.5,
  breakeven_relists: 3,
} as unknown as StationTradingRow;

const SAMPLE_ROW_B = {
  ...SAMPLE_ROW_A,
  type_id: 35,
  name: "Pyerite",
  zh_name: "类银超金属",
  en_name: "Pyerite",
} as unknown as StationTradingRow;

describe("OrderbookDrawer", () => {
  beforeEach(() => {
    resetShellStore();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("切换标的时丢弃过期响应，展示近 60 分钟活跃挂单与保本改单次数", async () => {
    const deferred: { resolve?: (r: Response) => void } = {};
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith("/34")) {
        return new Promise<Response>((resolve) => {
          deferred.resolve = resolve;
        });
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            competition_tag: "fierce",
            competition_1h: 7,
            rec_buy_price: 12.5,
            rec_sell_price: 15.0,
            sell_order_count: 1,
            buy_order_count: 1,
            sells: [{ order_id: 1, price: 15.0, volume_remain: 500, is_structure: false, updated_minutes_ago: 15 }],
            buys: [{ order_id: 2, price: 12.5, volume_remain: 300, is_structure: true, range: "station", updated_minutes_ago: 120 }],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    });

    const { rerender } = render(
      <OrderbookDrawer regionId={10000002} hubName="Jita" row={SAMPLE_ROW_A} onClose={vi.fn()} />
    );
    rerender(
      <OrderbookDrawer regionId={10000002} hubName="Jita" row={SAMPLE_ROW_B} onClose={vi.fn()} />
    );

    expect(await screen.findByText("trade.station.orderbook.compIntense")).toBeInTheDocument();
    expect(screen.getByText("trade.station.orderbook.breakevenRelists")).toBeInTheDocument();
    expect(screen.getByText("15m")).toBeInTheDocument();
    expect(screen.getByText("120m")).toBeInTheDocument();

    // 过期响应返回后不得覆盖新标的
    deferred.resolve?.(
      new Response(
        JSON.stringify({
          competition_tag: "mild",
          competition_1h: 0,
          sells: [],
          buys: [],
          sell_order_count: 0,
          buy_order_count: 0,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    await waitFor(() => {
      expect(screen.getByText("trade.station.orderbook.compIntense")).toBeInTheDocument();
    });
  });

  it("点击推荐买价会复制到剪贴板", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText, readText: vi.fn().mockResolvedValue("") },
    });

    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      return new Response(
        JSON.stringify({
          competition_tag: "mild",
          competition_1h: 1,
          rec_buy_price: 4.55,
          rec_sell_price: 5.25,
          sell_order_count: 0,
          buy_order_count: 0,
          sells: [],
          buys: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    render(<OrderbookDrawer regionId={10000002} hubName="Jita" row={SAMPLE_ROW_A} onClose={vi.fn()} />);

    const buyBtn = await screen.findByText("trade.station.orderbook.recBuyHint");
    fireEvent.click(buyBtn.closest("button") as HTMLButtonElement);
    expect(writeText).toHaveBeenCalledWith("4.55");
  });
});
