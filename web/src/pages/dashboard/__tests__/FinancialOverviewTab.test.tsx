/** 经营总览老数据智能衔接与 QueryToolbar 去除冗余「全物品」按钮回归测试。 */

import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { FinancialOverviewTab } from "../components/FinancialOverviewTab";
import { QueryToolbar } from "../../query/components/QueryToolbar";
import type { DashboardResp } from "../../query/types";
import type { FinancialOverviewResp } from "../types";

vi.mock("../../../components/chart/RhineEChart", () => ({
  RhineEChart: ({ option }: { option: { series?: Array<{ name?: string }> } }) => (
    <div data-testid="mock-echart">{option?.series?.map((s) => s.name).join(",") ?? "chart"}</div>
  ),
}));

vi.mock("../../query/components/AssetChartPanel", () => ({
  AssetChartPanel: () => <div data-testid="asset-chart-panel">ASSET_HISTORY</div>,
}));

const emptyOverview: FinancialOverviewResp = {
  ok: true,
  owner: "all",
  owners: [],
  range_key: "30d",
  exclude_internal: true,
  settings: { fuel_blocks_as_expense: false, last_synced_at: "" },
  kpi: {
    total_revenue: 0,
    gross_profit: 0,
    net_profit: 0,
    roi_pct: 0,
    operating_cashflow: 0,
    total_expenses: 0,
    deducted_expenses: 0,
    capitalized_job_tax_deduped: 0,
    broker_fee_count: 0,
    broker_fee_ratio_pct: 0,
    tax_and_fee_ratio_pct: 0,
    unmatched_sales_isk: 0,
    unmatched_sales_qty: 0,
    unmatched_estimated_profit: 0,
  },
  daily_series: [],
  expense_breakdown: { broker_fee: 0, sales_tax: 0, industry_tax: 0, facility_ops: 0 },
  top_profit: [],
  top_loss: [],
};

const dashboardWithHistory = {
  range_key: "month",
  include_corp_wallet: false,
  corp_wallet_setting: false,
  wallet_balance: 1_000_000,
  parquet_ready: true,
  asset_history: [{ date: "2026-12-01", total: 1_000_000 }],
  asset_baseline_date: "2026-12-01",
  asset_series_meta: [],
  asset_summary: [],
  occupancy: { summary: "", slot_total: 0, rows: [], by_char: [] },
  buy_orders: [],
  sell_orders: [],
  open_order_summary: {
    total_count: 0,
    buy_count: 0,
    sell_count: 0,
    total_value: 0,
    last_import_at: "",
    esi_orders_synced_at: "",
    text: "",
  },
} as DashboardResp;

describe("FinancialOverviewTab legacy data bridge", () => {
  it("无财务流水但有资产历史时默认展示资产净值曲线，点击切换后展示损益图", () => {
    render(
      <FinancialOverviewTab
        overview={emptyOverview}
        dashboard={dashboardWithHistory}
        assetRangeKey="month"
        hiddenSeries={{}}
        assetChartOption={{}}
        onAssetRangeChange={() => {}}
        onToggleSeries={() => {}}
        onOpenItemsTab={() => {}}
        setNav={() => {}}
      />
    );
    expect(screen.getByTestId("asset-chart-panel")).toBeTruthy();

    fireEvent.click(screen.getByText("dashboard.overview.switchToPnl"));
    expect(screen.queryByTestId("asset-chart-panel")).toBeNull();
  });

  it("有财务流水时默认展示损益曲线", () => {
    const filled: FinancialOverviewResp = {
      ...emptyOverview,
      daily_series: [{ date: "2026-12-01", operating_cashflow: 100, realized_profit: 50, revenue: 200 }],
    };
    render(
      <FinancialOverviewTab
        overview={filled}
        dashboard={dashboardWithHistory}
        assetRangeKey="month"
        hiddenSeries={{}}
        assetChartOption={{}}
        onAssetRangeChange={() => {}}
        onToggleSeries={() => {}}
        onOpenItemsTab={() => {}}
        setNav={() => {}}
      />
    );
    expect(screen.queryByTestId("asset-chart-panel")).toBeNull();
    expect(screen.getAllByTestId("mock-echart").length).toBeGreaterThan(0);
    expect(screen.getAllByRole("separator").length).toBeGreaterThanOrEqual(2);
  });
});

describe("QueryToolbar", () => {
  it("不再渲染冗余的「全物品」按钮", () => {
    render(
      <QueryToolbar
        queryText=""
        onQueryTextChange={() => {}}
        onDebouncedQueryChange={() => {}}
        onSubmitSearch={() => {}}
        searchInputRef={React.createRef()}
        onSearchFocus={() => {}}
        onSearchBlur={() => {}}
        dropdownList={[]}
        suggestions={[]}
        onSelectItem={() => {}}
        onClear={() => {}}
        onOpenSearchDialog={() => {}}
        selectedId={null}
        onCompare={() => {}}
        onAdvice={() => {}}
        onAddToWatchlist={() => {}}
        onAskAi={() => {}}
        region="Jita"
        onRegionChange={() => {}}
      />
    );
    expect(screen.queryByText("query.toolbar.allItems")).toBeNull();
    expect(screen.getByText("query.toolbar.quickSearch")).toBeTruthy();
  });
});
