import { describe, expect, it } from "vitest";
import { buildTreeIndex, formatAgeText, formatOrderChange } from "../helpers";

describe("trade helpers exact formatting and market tree index", () => {
  it("formatOrderChange renders exact direction arrows for positive/negative/zero deltas and dash for nullish", () => {
    expect(formatOrderChange(null)).toBe("—");
    expect(formatOrderChange(undefined)).toBe("—");
    expect(formatOrderChange(Number.NaN)).toBe("—");

    const pos = formatOrderChange(12.4);
    const neg = formatOrderChange(-5.1);
    const zero = formatOrderChange(0);

    expect(pos).toContain("↓");
    expect(pos).toContain("12");
    expect(neg).toContain("↑");
    expect(neg).toContain("5");
    expect(zero).not.toContain("↑");
    expect(zero).not.toContain("↓");
    expect(zero).toContain("0");
  });

  it("formatAgeText parses UTC timestamps without T and never returns NaN/Invalid Date", () => {
    expect(formatAgeText(null)).toBe(formatAgeText(""));
    const plain = formatAgeText("2020-01-01 00:00:00");
    const iso = formatAgeText("2020-01-01T00:00:00Z");
    expect(plain.length).toBeGreaterThan(0);
    expect(plain).not.toMatch(/NaN|Invalid/i);
    expect(iso).not.toMatch(/NaN|Invalid/i);
    expect(formatAgeText("not-a-timestamp")).toBe("not-a-timestamp");
  });

  it("buildTreeIndex produces DFS order with depth and returns full subtree IDs", () => {
    const idx = buildTreeIndex([
      { id: 1, parent_id: null, name: "船舶" },
      { id: 2, parent_id: 1, name: "护卫舰" },
      { id: 3, parent_id: 2, name: "突击护卫" },
      { id: 4, parent_id: 1, name: "驱逐舰" },
    ]);

    expect(idx.ordered.map((n) => [n.id, n.depth, n.hasChildren])).toEqual([
      [1, 0, true],
      [2, 1, true],
      [3, 2, false],
      [4, 1, false],
    ]);
    expect(idx.getSubtreeIds(1).sort((a, b) => a - b)).toEqual([1, 2, 3, 4]);
    expect(idx.getSubtreeIds(2).sort((a, b) => a - b)).toEqual([2, 3]);
    expect(idx.getSubtreeIds(3)).toEqual([3]);
    expect(idx.nodeMap.get(4)?.name).toBe("驱逐舰");
  });
});
