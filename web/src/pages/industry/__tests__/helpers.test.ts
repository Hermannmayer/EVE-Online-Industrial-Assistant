import { describe, it, expect } from "vitest";
import {
  buildChildCounts,
  buildVisibleRows,
  fmtDhms,
  getBlueprintCellInfo,
  getMarginTierMeta,
} from "../helpers";
import type { ExtendedPlanRow } from "../types";

function makePlan(partial: Partial<ExtendedPlanRow> & { id: number }): ExtendedPlanRow {
  return {
    product_name: `Item-${partial.id}`,
    status: "pending",
    parallels: 1,
    runs: 1,
    ...partial,
  } as ExtendedPlanRow;
}

describe("industry helpers: margins, BPO detection, child counts and DFS tree", () => {
  it("classifies margin tiers and formats durations", () => {
    expect(getMarginTierMeta(50).prefix).toBe("★ ");
    expect(getMarginTierMeta(25).cls).not.toBe(getMarginTierMeta(-5).cls);
    expect(getMarginTierMeta(10).cls).not.toBe(getMarginTierMeta(0).cls);
    expect(fmtDhms(90061)).toContain("1");
    expect(fmtDhms(0)).toBeTruthy();
  });

  it("identifies BPO (bp_runs === null) with zero shortage when bound line meets need", () => {
    const info = getBlueprintCellInfo(
      makePlan({
        id: 1,
        bp_name: "Drake Blueprint",
        bp_runs: null,
        me_level: 10,
        te_level: 20,
        parallels: 1,
        need_blueprints: 1,
        bound_blueprint_ids: [1],
      })
    );
    expect(info.shortBy).toBe(0);
    expect(info.text).toBeTruthy();
  });

  it("builds child counts and orders shared sub-plans under group_id === -1", () => {
    const plans: ExtendedPlanRow[] = [
      makePlan({ id: 1, group_id: 10, indent: 0, has_children: true }),
      makePlan({ id: 2, group_id: 10, indent: 1 }),
      makePlan({ id: 3, group_id: -1, indent: 1 }),
    ];
    const counts = buildChildCounts(plans);
    expect(counts.byGroup[10]).toBe(1);
    expect(counts.shared).toBe(1);

    const visibleCollapsed = buildVisibleRows(plans, new Set(), 0, true);
    expect(visibleCollapsed.some((r) => r.id === 1)).toBe(true);
    expect(visibleCollapsed.some((r) => r.id === 2)).toBe(false);

    const visibleExpanded = buildVisibleRows(plans, new Set([10, -1]), 0, true);
    expect(visibleExpanded.some((r) => r.id === 2)).toBe(true);
    expect(visibleExpanded.some((r) => r.id === 3)).toBe(true);
  });
});
