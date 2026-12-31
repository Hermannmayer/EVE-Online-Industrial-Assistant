/**
 * EftDoctrinePlanDialog 回归测试：自动区分可造项与直买项，并按套数倍率预填数量。
 */

import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { EftDoctrinePlanDialog } from "../components/EftDoctrinePlanDialog";
import type { EstimateRow } from "../types";

const BASE_ROW: EstimateRow = {
  row_index: 0,
  matched: true,
  selected: true,
  type_id: 587,
  name: "裂谷级",
  raw_name: "Rifter",
  en_name: "Rifter",
  qty: 1,
  unit_volume: 2500,
  volume: 2500,
  portion_size: 1,
  refine_batches: 0,
  sell_price: 450000,
  buy_price: 410000,
  unit_price: 450000,
  sell_unit: 450000,
  buy_unit: 410000,
  avg_unit: 430000,
  sell_total: 450000,
  buy_total: 410000,
  avg_total: 430000,
  custom_price: null,
  custom_total: null,
  refine_value: null,
  refine_yield: null,
  is_ore: false,
  ore_skill_name: "",
  me: 0,
  te: 0,
  has_blueprint: true,
};

describe("EftDoctrinePlanDialog", () => {
  it("splits buildable vs direct-buy items and submits qty multiplied by fitMultiplier", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    const rows: EstimateRow[] = [
      BASE_ROW,
      {
        ...BASE_ROW,
        row_index: 1,
        type_id: 999001,
        name: "势力微跃",
        en_name: "Republic Fleet 5MN Microwarpdrive",
        qty: 2,
        has_blueprint: false,
      },
    ];

    render(
      <EftDoctrinePlanDialog
        open={true}
        onOpenChange={vi.fn()}
        fitName="Fleet Rifter"
        fitMultiplier={10}
        rows={rows}
        onConfirm={onConfirm}
      />
    );

    expect(screen.getByText("裂谷级")).toBeInTheDocument();
    expect(screen.getByText("势力微跃")).toBeInTheDocument();
    const qtyInput = screen.getByRole("spinbutton") as HTMLInputElement;
    expect(qtyInput.value).toBe("10");

    fireEvent.click(screen.getByRole("button", { name: "estimate.doctrine.confirmAdd" }));
    await waitFor(() => {
      expect(onConfirm).toHaveBeenCalledWith([{ row: rows[0], qty: 10 }]);
    });
  });
});
