/**
 * useStationTrading 回归测试：200ms 防抖扫描、切 Rens/Hek 自动禁用卫星买单与 resetFilters。
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useStationTrading } from "../useStationTrading";

describe("useStationTrading", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("200ms 防抖发起扫描；切至 Rens/Hek 时请求参数强制 use_satellite_buy=false", async () => {
    vi.useFakeTimers();
    const scanUrls: string[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/commerce/station-trading/scan")) {
        scanUrls.push(url);
        return new Response(
          JSON.stringify({ profile: null, total_matched: 0, elapsed_ms: 1, items: [] }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ names: [], esi_meta: {} }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() => useStationTrading());

    await act(async () => {
      await vi.advanceTimersByTimeAsync(250);
    });
    expect(scanUrls).toHaveLength(1);

    act(() => {
      result.current.setUseSatelliteBuy(true);
      result.current.setRegionId(10000042); // Hek (no satellite)
    });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });
    expect(scanUrls).toHaveLength(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(150);
    });
    expect(scanUrls).toHaveLength(2);
    expect(scanUrls[1]).toContain("region_id=10000042");
    expect(scanUrls[1]).toContain("use_satellite_buy=false");
  });

  it("resetFilters 重置筛选条件但保留当前星域与卫星买单开关", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      return new Response(JSON.stringify({ names: [], items: [], total_matched: 0, elapsed_ms: 0 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() => useStationTrading());
    act(() => {
      result.current.setRegionId(10000043);
      result.current.setUseSatelliteBuy(true);
      result.current.setKeyword("PLEX");
      result.current.setMinNetMarginPct(15);
    });

    act(() => {
      result.current.resetFilters();
    });

    expect(result.current.keyword).toBe("");
    expect(result.current.minNetMarginPct).toBe(3.0);
    expect(result.current.regionId).toBe(10000043);
    expect(result.current.useSatelliteBuy).toBe(true);
  });
});
