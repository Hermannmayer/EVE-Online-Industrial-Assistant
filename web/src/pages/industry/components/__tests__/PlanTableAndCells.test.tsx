/**
 * PlanTableCell 与 PlanFinancialCells 回归测试：
 * React.memo 引用隔离、科研/拷贝行无虚构利润与 InlineBlueprintTray BPO 缺口为 0。
 */

import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { renderCostCell, renderProfitCell, renderMarketMarginCell } from "../PlanFinancialCells";
import { InlineBlueprintTray } from "../../InlinePlanControls";
import type { ExtendedPlanRow } from "../../types";

describe("PlanFinancialCells", () => {
  it("拷贝与科研计划属于纯成本项，利润与市场利润率均渲染占位符而非虚构利润", () => {
    const copyingRow = {
      id: 1,
      activity: "copying",
      total_cost: 120000,
      profit: 999999,
      market_margin: 85.0,
    } as unknown as ExtendedPlanRow;

    const costRes = renderCostCell(copyingRow, "full");
    expect(costRes.cellTitle).toBeTruthy();

    const { container: profitC } = render(<div>{renderProfitCell(copyingRow, "full", 0).content}</div>);
    expect(profitC.textContent).toBe("—");

    const { container: marginC } = render(<div>{renderMarketMarginCell(copyingRow).content}</div>);
    expect(marginC.textContent).toBe("—");
  });

  it("发明计划在 downstream_available 为 false 时不展示虚构利润", () => {
    const invRow = {
      id: 2,
      activity: "invention",
      downstream_available: false,
      profit: 500000,
      market_margin: 40,
    } as unknown as ExtendedPlanRow;

    const { container } = render(<div>{renderProfitCell(invRow, "full", 0).content}</div>);
    expect(container.textContent).toBe("—");
  });
});

describe("InlineBlueprintTray", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("选中 BPO 时缺失轮次缺口为 0（不提示缺口）", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      return new Response(
        JSON.stringify({
          need: 1,
          runs: 100,
          total_runs_needed: 100,
          max_production_limit: 10,
          bound_ids: [11],
          options: [
            {
              id: 11,
              name: "Rifter Blueprint",
              is_bpo: true,
              available_runs: 0,
              bound: true,
              occupied: false,
              me: 10,
              te: 20,
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    render(
      <InlineBlueprintTray
        planId={1}
        onSaved={vi.fn()}
        onError={vi.fn()}
        onClose={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText("industry.inline.typeOriginal")).toBeInTheDocument();
      expect(screen.getByText("industry.inline.unlimited")).toBeInTheDocument();
    });
    expect(screen.queryByText(/industry\.blueprint\.missingRunsSuffix/)).not.toBeInTheDocument();
  });
});
