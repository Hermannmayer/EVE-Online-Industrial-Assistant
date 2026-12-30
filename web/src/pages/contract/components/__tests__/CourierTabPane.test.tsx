/**
 * CourierTabPane 回归测试：默认 npcOnly=true/total_isk_per_jump、403 私有建筑禁用交互与勾选超 20 条拦截。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { CourierTabPane } from "../CourierTabPane";
import { useShellStore } from "../../../../stores/useShellStore";
import { mockVirtualizerMeasurements, resetShellStore } from "../../../../test/helpers";

describe("CourierTabPane", () => {
  beforeEach(() => {
    resetShellStore();
    window.localStorage.clear();
    mockVirtualizerMeasurements(800, 1200);
    Object.defineProperty(HTMLElement.prototype, "clientHeight", { configurable: true, value: 800 });
    Object.defineProperty(HTMLElement.prototype, "scrollHeight", { configurable: true, value: 800 });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("默认带 npc_only=true 与 sort_by=total_isk_per_jump；403 私有建筑禁用勾选；超过 20 条拦截", async () => {
    const items = Array.from({ length: 22 }, (_, idx) => ({
      contract_id: 100 + idx,
      start_name: `Station ${idx}`,
      start_system_name: "Jita",
      start_security: 0.9,
      start_is_structure: idx === 0,
      end_name: `Dest ${idx}`,
      end_system_name: "Amarr",
      end_security: 1.0,
      end_is_structure: false,
      volume: 1000,
      collateral: 1_000_000,
      reward: 5_000_000,
      jumps: 10,
      isk_per_jump: 500_000,
      high_risk_systems: [],
      risk_flags: idx === 0 ? ["structure_private_403"] : [],
    }));

    let scanUrl = "";
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/commerce/contracts/courier/scan")) {
        scanUrl = url;
        return new Response(
          JSON.stringify({ total_matched: items.length, elapsed_ms: 5, items }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<CourierTabPane regionId={10000002} />);

    await waitFor(() => {
      expect(scanUrl).toContain("npc_only=true");
      expect(scanUrl).toContain("sort_by=total_isk_per_jump");
      expect(screen.getByText(/Station 0/)).toBeInTheDocument();
    });

    const checkboxes = screen.getAllByRole("checkbox");
    const rowCheckboxes = checkboxes.filter((cb) => {
      const rowText = cb.parentElement?.parentElement?.textContent || "";
      return rowText.includes("Station ");
    });
    expect(rowCheckboxes.length).toBeGreaterThanOrEqual(22);
    expect(rowCheckboxes[0]).toBeDisabled();

    for (let i = 1; i <= 21; i++) {
      fireEvent.click(rowCheckboxes[i]);
    }

    const toasts = useShellStore.getState().toasts;
    expect(toasts.some((t) => t.title === "contract.courierx.limitTitle")).toBe(true);
  });
});
