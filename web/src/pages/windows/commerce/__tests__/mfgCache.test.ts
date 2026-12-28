import { describe, it, expect, beforeEach, vi } from "vitest";
import {
  buildMfgQueryCacheKey,
  getCachedMfgChars,
  getCachedMfgResults,
  getCachedMfgTree,
  getMfgUiState,
  invalidateMfgCache,
  patchMfgUiState,
  resetMfgCacheForTest,
  setCachedMfgChars,
  setCachedMfgResults,
  setCachedMfgTree,
} from "../manufacturable/mfgCache";
import { calcRunsForDuration } from "../mfgModel";
import type { MfgResp } from "../types";

function makeResp(tag: string): MfgResp {
  return {
    hub: "Jita",
    items: [],
    count: 0,
    total_matched: 0,
    has_any_prices: true,
    history_missing: false,
    history_stale: false,
    categories: [{ key: tag, label: tag }],
  };
}

describe("mfgCache LRU, TTL and scoped invalidation", () => {
  beforeEach(() => {
    resetMfgCacheForTest();
    vi.useRealTimers();
  });

  it("normalizes query key and enforces 30-entry LRU eviction", () => {
    const base = {
      q: "  trit ",
      group_id: null,
      category: "all",
      stock_filter: "all",
      sales_filter: "all",
      min_margin: 10,
      limit: 500,
      fetch_all: false,
      hub: "Jita",
      char_name: "main",
      tax: 1.5,
      bp_me: 10,
      bp_te: 20,
      price_type_mat: "tiered",
      price_type_prod: "sell",
    };
    expect(buildMfgQueryCacheKey(base)).toBe(buildMfgQueryCacheKey({ ...base, q: "trit" }));

    for (let i = 0; i < 31; i += 1) {
      setCachedMfgResults(`k-${i}`, makeResp(`r-${i}`));
    }
    expect(getCachedMfgResults("k-0")).toBeNull();
    expect(getCachedMfgResults("k-30")?.categories?.[0]?.key).toBe("r-30");
  });

  it("invalidates by scope (results / chars / all) and preserves UI state", () => {
    setCachedMfgTree({ nodes: [], categories: [] });
    setCachedMfgChars(["main"]);
    setCachedMfgResults("k1", makeResp("v1"));
    patchMfgUiState({ selectedTreeId: 42, selectedTreeName: "Ships", expandedIds: [1, 2] });

    invalidateMfgCache("results");
    expect(getCachedMfgResults("k1")).toBeNull();
    expect(getCachedMfgChars()).toEqual(["main"]);
    expect(getCachedMfgTree()).not.toBeNull();

    invalidateMfgCache("chars");
    expect(getCachedMfgChars()).toBeNull();
    expect(getCachedMfgTree()).not.toBeNull();

    invalidateMfgCache("all");
    expect(getCachedMfgTree()).toBeNull();
    expect(getMfgUiState().selectedTreeId).toBe(42);
  });

  it("computes duration-based runs with TE adjustment, floor/ceil and exceedsTarget", () => {
    const floorRes = calcRunsForDuration(2, 24, 0, 20, "floor");
    expect(floorRes.runs).toBe(2);
    expect(floorRes.exceedsTarget).toBe(false);

    const ceilRes = calcRunsForDuration(2, 24, 0, 20, "ceil");
    expect(ceilRes.runs).toBe(3);

    const slowRes = calcRunsForDuration(0.5, 24, 0, 0, "floor");
    expect(slowRes.runs).toBe(1);
    expect(slowRes.estHours).toBeCloseTo(48, 1);
    expect(slowRes.exceedsTarget).toBe(true);

    const invalid = calcRunsForDuration(0, 24, 0, 0, "floor");
    expect(invalid).toEqual({ runs: 1, estHours: 0, exceedsTarget: false });
  });
});
