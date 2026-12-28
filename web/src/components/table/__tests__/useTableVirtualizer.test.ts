import { renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useTableVirtualizer } from "../useTableVirtualizer";

describe("useTableVirtualizer", () => {
  it("returns empty indices and zero padding for empty list", () => {
    const { result } = renderHook(() => useTableVirtualizer(0));
    expect(result.current.indices).toEqual([]);
    expect(result.current.topPad).toBe(0);
    expect(result.current.bottomPad).toBe(0);
  });

  it("falls back to first 50 rows when container has zero height in jsdom", () => {
    const { result: large } = renderHook(() => useTableVirtualizer(120));
    expect(large.current.indices).toHaveLength(50);
    expect(large.current.indices[0]).toBe(0);
    expect(large.current.indices[49]).toBe(49);
    expect(large.current.topPad).toBe(0);
    expect(large.current.bottomPad).toBe(0);

    const { result: small } = renderHook(() => useTableVirtualizer(12));
    expect(small.current.indices).toHaveLength(12);
    expect(small.current.indices[11]).toBe(11);
  });

  it("respects custom fallbackLimit option", () => {
    const { result } = renderHook(() => useTableVirtualizer(40, { fallbackLimit: 10 }));
    expect(result.current.indices).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 9]);
  });
});
