/**
 * RhineDataTable 核心交互回归测试：虚拟化、数值列首次降序与持久化、多选/Shift连选、Ctrl+C 复制 TSV 与列显隐。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ColumnDef } from "@tanstack/react-table";
import { RhineDataTable } from "../RhineDataTable";
import { mockVirtualizerMeasurements, resetShellStore } from "../../../test/helpers";

interface RowItem {
  id: string;
  name: string;
  profit: number;
}

const SAMPLE_ROWS: RowItem[] = [
  { id: "r1", name: "Tritanium", profit: 100 },
  { id: "r2", name: "Pyerite", profit: 500 },
  { id: "r3", name: "Mexallon", profit: 250 },
];

const COLUMNS: ColumnDef<RowItem, unknown>[] = [
  { accessorKey: "name", header: "Item", size: 160, meta: { stretch: true } },
  { accessorKey: "profit", header: "Profit", size: 120, meta: { numeric: true } },
];

describe("RhineDataTable", () => {
  beforeEach(() => {
    resetShellStore();
    mockVirtualizerMeasurements(400, 900);
    Object.defineProperty(HTMLElement.prototype, "clientHeight", {
      configurable: true,
      value: 400,
    });
    Object.defineProperty(HTMLElement.prototype, "clientWidth", {
      configurable: true,
      value: 900,
    });
    Object.defineProperty(HTMLElement.prototype, "scrollHeight", {
      configurable: true,
      value: 400,
    });
    window.localStorage.clear();
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("数值列默认首次降序排序并持久化到 localStorage", () => {
    render(
      <RhineDataTable
        data={SAMPLE_ROWS}
        columns={COLUMNS}
        persistKey="test.tbl"
        getRowId={(r) => r.id}
      />
    );

    const profitHeader = screen.getByText("Profit");
    fireEvent.click(profitHeader);

    const saved = JSON.parse(window.localStorage.getItem("rhine_table_sort_v1") || "{}");
    expect(saved["test.tbl"]).toEqual([{ id: "profit", desc: true }]);

    const renderedNames = screen.getAllByText(/Tritanium|Pyerite|Mexallon/).map((el) => el.textContent);
    expect(renderedNames).toEqual(["Pyerite", "Mexallon", "Tritanium"]);
  });

  it("支持 Click、Ctrl 多选、Shift 连选并通过 Ctrl+C 复制 TSV", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText, readText: vi.fn().mockResolvedValue("") },
    });

    render(
      <RhineDataTable
        data={SAMPLE_ROWS}
        columns={COLUMNS}
        getRowId={(r) => r.id}
      />
    );

    const row1 = screen.getByText("Tritanium");
    const row3 = screen.getByText("Mexallon");
    fireEvent.click(row1);
    fireEvent.click(row3, { shiftKey: true });

    const tableRoot = row1.closest("[tabindex='0']") as HTMLElement;
    fireEvent.keyDown(tableRoot, { key: "c", ctrlKey: true });

    await waitFor(() => {
      expect(writeText).toHaveBeenCalledTimes(1);
    });
    const tsv = writeText.mock.calls[0][0] as string;
    expect(tsv).toBe("Item\tProfit\nTritanium\t100\nPyerite\t500\nMexallon\t250");
  });

  it("表头右键菜单可切换列显隐", async () => {
    render(
      <RhineDataTable
        data={SAMPLE_ROWS}
        columns={COLUMNS}
        persistKey="test.vis"
        getRowId={(r) => r.id}
      />
    );

    expect(screen.getByText("500")).toBeInTheDocument();
    const headerText = screen.getByText("Profit");
    fireEvent.contextMenu(headerText);

    const menuItems = await screen.findAllByText("Profit");
    expect(menuItems.length).toBeGreaterThanOrEqual(2);
    fireEvent.click(menuItems[menuItems.length - 1]);

    await waitFor(() => {
      expect(screen.queryByText("500")).not.toBeInTheDocument();
    });
  });
});
