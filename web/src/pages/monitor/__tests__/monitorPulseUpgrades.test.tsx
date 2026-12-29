/**
 * 市场脉搏与 PLEX/SP/宏观风向回归测试。
 */

import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { TFunction } from "i18next";

const STABLE_T = ((key: string, opts?: Record<string, unknown>) => {
  if (opts && "pct" in opts) return `${key}:${String(opts.pct)}`;
  return key;
}) as unknown as TFunction;

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: STABLE_T,
    i18n: { language: "zh-CN", resolvedLanguage: "zh-CN", changeLanguage: vi.fn(), t: STABLE_T },
  }),
  initReactI18next: { type: "3rdParty", init: () => {} },
  Trans: ({ children }: { children: unknown }) => children,
}));

vi.mock("../../../components/chart/RhineEChart", () => ({
  RhineEChart: ({ option }: { option: { series?: Array<{ name?: string }> } }) => (
    <div data-testid="mock-rhine-echart">{option.series?.[0]?.name ?? ""}</div>
  ),
}));

import { buildPulseTrendOption } from "../components/pulse/pulseChartOptions";
import { PlexSpMetricCards } from "../components/plexSp/PlexSpMetricCards";
import { MacroMatrixPane } from "../MacroMatrixPane";
import type { PlexResponse, PlexSpChartMode } from "../types/plexSp";

describe("monitor pulse / plexSp / macro regressions", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("buildPulseTrendOption 在绝对 ISK 模式下格式化 Y 轴并在 tooltip 中展示隐含毛利与毛利率", () => {
    const option = buildPulseTrendOption(
      {
        dates: ["2026-12-01", "2026-12-02"],
        product_series: [1_000_000_000, 1_200_000_000],
        cost_series: [800_000_000, 900_000_000],
        turnover_series: [5_000_000_000, 6_000_000_000],
      },
      true,
      STABLE_T
    );

    const yAxes = option.yAxis as Array<{ axisLabel?: { formatter?: (v: number) => string } }>;
    expect(yAxes[0]?.axisLabel?.formatter?.(1_500_000_000)).toContain("B");

    const tooltip = option.tooltip as { formatter?: (params: unknown) => string };
    const html = tooltip.formatter?.([{ axisValue: "2026-12-02", dataIndex: 1 }]) ?? "";
    expect(html).toContain("monitor.pulse.seriesProductIndex");
    expect(html).toContain("monitor.pulse.seriesMaterialCostIndex");
    expect(html).toContain("monitor.pulse.tooltipImpliedMargin");
    expect(html).toContain("monitor.pulse.tooltipMarginPct");
    expect(html).toContain("+25.00%");
  });

  it("PlexSpMetricCards 点击 4 张卡片正确触发 onSelectChartMode", () => {
    const selected: PlexSpChartMode[] = [];
    const data: PlexResponse = {
      use_accounting_tax: true,
      sales_tax_pct: 3.37,
      broker_fee_pct: 1.5,
      plex_price: 5_200_000,
      plex_chg_7d: 2.04,
      extractor_price: 481_800_000,
      extractor_chg_7d: 1.45,
      injector_price: 720_300_000,
      injector_chg_7d: 0.3,
      brain_net_profit: 214_190_000,
      brain_margin_pct: 44.5,
      omega_monthly_isk: 2_600_000_000,
      skill_farm_monthly_net: -1_790_000_000,
      single_slot_monthly_gross: 805_350_000,
      breakeven_plex_isk: 1_610_000,
      breakeven_plex_500: 805_000_000,
    };

    render(
      <PlexSpMetricCards
        data={data}
        chartMode="plex"
        onSelectChartMode={(mode) => selected.push(mode)}
      />
    );

    fireEvent.click(screen.getByText("monitor.plex.plexMetricTitle"));
    fireEvent.click(screen.getByText("monitor.plex.extractorCardTitle"));
    fireEvent.click(screen.getByText("monitor.plex.injectorCardTitle"));
    fireEvent.click(screen.getByText("monitor.plex.brainProfitTitle"));

    expect(selected).toEqual(["plex", "extractor", "injector", "brain"]);
  });

  it("MacroMatrixPane 渲染 6 张 MER 风向卡并支持点击 MPI 卡片展开与收起走势图", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/pulse/mer")) {
        return new Response(
          JSON.stringify({
            cards: [
              { key: "mpi", label: "MPI", chg7: 3.4, chg30: 7.2 },
              { key: "pppi", label: "PPPI", chg7: 1.1, chg30: 2.3 },
              { key: "sppi", label: "SPPI", chg7: -1.5, chg30: 2.1 },
              { key: "cpi", label: "CPI", chg7: 0.8, chg30: 1.4 },
              { key: "plex", label: "PLEX", chg7: 4.8, chg30: 9.6 },
            ],
            series: [
              {
                key: "mpi",
                label: "MPI",
                points: [
                  { date: "2026-12-27", value: 100 },
                  { date: "2026-12-28", value: 103.4 },
                ],
              },
            ],
            breadth: { advancers: 4550, decliners: 4582 },
            diagnosis: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/api/pulse/macro")) {
        return new Response(JSON.stringify({ sectors: [], updated_date: "2026-12-28" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<MacroMatrixPane regionId={10000002} />);

    await waitFor(() => {
      expect(screen.getByText("+3.4%")).toBeTruthy();
      expect(screen.getByText("+1.1%")).toBeTruthy();
      expect(screen.getByText("-1.5%")).toBeTruthy();
      expect(screen.getByText("+0.8%")).toBeTruthy();
      expect(screen.getByText("+4.8%")).toBeTruthy();
      expect(screen.getByText("monitor.macro.marketBreadth")).toBeTruthy();
    });

    const mpiCard = screen.getByText("monitor.macro.cardMpiLabel").closest("button");
    expect(mpiCard).toBeTruthy();
    fireEvent.click(mpiCard!);

    await waitFor(() => {
      expect(screen.getByTestId("mock-rhine-echart")).toBeTruthy();
      expect(screen.getByText("monitor.common.collapse")).toBeTruthy();
    });

    fireEvent.click(screen.getByText("monitor.common.collapse"));
    await waitFor(() => {
      expect(screen.queryByTestId("mock-rhine-echart")).toBeNull();
    });
  });
});
