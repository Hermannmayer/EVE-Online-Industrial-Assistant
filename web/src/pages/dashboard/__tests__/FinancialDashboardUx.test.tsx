/** 市场树折叠、挂单 Inline 订单簿与区域筛选、以及经营总览高密度重组回归测试。 */

import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { filterVisibleTreeNodes } from "../../query/format";
import { OpenOrdersPanel } from "../../query/components/OpenOrdersPanel";
import type { DashboardResp, MarketTreeNode } from "../../query/types";

vi.mock("../../../components/table/RhineDataTable", () => ({
  RhineDataTable: ({
    data,
    onRowClick,
  }: {
    data: Array<{ order_id: number; name: string }>;
    onRowClick?: (row: { order_id: number; name: string }) => void;
  }) => (
    <div>
      {data.map((row) => (
        <button key={row.order_id} type="button" onClick={() => onRowClick?.(row)}>
          {row.name}
        </button>
      ))}
    </div>
  ),
}));

vi.mock("../../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api");
  return {
    ...actual,
    apiGet: vi.fn().mockResolvedValue({
      ok: true,
      type_id: 587,
      region: "Jita",
      source: "live",
      cached: false,
      status: "ok",
      error: "",
      fetched_at: "2027-01-01 12:00:00",
      best_buy: 500_000,
      best_sell: 600_000,
      sell_orders: [
        { rank: 1, order_id: 1001, price: 600_000, volume_remain: 5, volume_total: 10, location_id: 60003760, location_name: "Jita IV-4", issued: "", duration: 90 },
      ],
      buy_orders: [
        { rank: 1, order_id: 2001, price: 500_000, volume_remain: 8, volume_total: 10, location_id: 60003760, location_name: "Jita IV-4", issued: "", duration: 90 },
      ],
    }),
  };
});

describe("filterVisibleTreeNodes has_children compatibility", () => {
  it("兼容后端 has_children 字段，默认折叠子节点，展开后可见", () => {
    const nodes: MarketTreeNode[] = [
      { id: 1, name: "Ships", depth: 0, parent: null, has_children: true },
      { id: 2, name: "Frigates", depth: 1, parent: 1, has_children: false },
      { id: 3, name: "Modules", depth: 0, parent: null, has_children: false },
    ];
    const collapsed = filterVisibleTreeNodes(nodes, new Set());
    expect(collapsed.map((n) => n.id)).toEqual([1, 3]);
    expect(collapsed[0].hasChildren).toBe(true);

    const expanded = filterVisibleTreeNodes(nodes, new Set([1]));
    expect(expanded.map((n) => n.id)).toEqual([1, 2, 3]);
  });
});

describe("OpenOrdersPanel inline orderbook drawer", () => {
  it("点击挂单行 Inline 展开订单簿而不触发跳页", async () => {
    const onSelectItem = vi.fn();
    const dashboard = {
      range_key: "month",
      include_corp_wallet: false,
      corp_wallet_setting: false,
      wallet_balance: 0,
      parquet_ready: true,
      asset_history: [],
      asset_baseline_date: "",
      asset_series_meta: [],
      asset_summary: [],
      occupancy: { summary: "", slot_total: 0, rows: [], by_char: [] },
      buy_orders: [],
      sell_orders: [
        {
          order_id: 1001,
          type_id: 587,
          name: "Rifter",
          is_buy: false,
          price: 600_000,
          volume_remain: 5,
          volume_total: 10,
          location_name: "Jita IV-4",
          region_id: 10000002,
          region_name: "Jita",
          char_name: "Pilot",
          position_status: "first",
          position_text: "1st",
          position_detail: "1st",
          position_token: "ACCENT_GREEN",
          market_best_price: 600_000,
          market_time: "",
          is_not_first: false,
        },
      ],
      open_order_summary: {
        total_count: 1,
        buy_count: 0,
        sell_count: 1,
        total_value: 3_000_000,
        last_import_at: "",
        esi_orders_synced_at: "",
        text: "",
      },
    } as DashboardResp;

    render(
      <OpenOrdersPanel
        dashboard={dashboard}
        esiSyncBusy={false}
        orderStatusMsg=""
        walletInput=""
        onWalletInputChange={() => {}}
        onWalletBlur={() => {}}
        onRecordWallet={() => {}}
        onToggleCorpWallet={() => {}}
        onSyncEsi={() => {}}
        onReadOrders={() => {}}
        onPasteWalletJournal={() => {}}
        onDiagnoseOrders={() => {}}
        onSelectItem={onSelectItem}
      />
    );

    fireEvent.click(screen.getByText("Rifter"));
    await waitFor(() => {
      expect(screen.getByTestId("inline-orderbook-drawer")).toBeTruthy();
    });
    expect(onSelectItem).not.toHaveBeenCalled();
  });
});
