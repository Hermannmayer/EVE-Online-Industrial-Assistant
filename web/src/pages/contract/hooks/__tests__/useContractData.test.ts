/**
 * useContractData 与 useContractRegions 回归测试：
 * 默认高安 0.45/防骗参数、拍卖出价乐观核验移除 unverified_bid 与 open-in-game 失败降级复制。
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";

const STABLE_T = (key: string) => key;
vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: STABLE_T,
    i18n: { language: "zh-CN", resolvedLanguage: "zh-CN", changeLanguage: vi.fn(), t: STABLE_T },
  }),
  initReactI18next: { type: "3rdParty", init: () => {} },
  Trans: ({ children }: { children: unknown }) => children,
}));

import { useContractData } from "../useContractData";
import { useContractRegions } from "../useContractRegions";
import { resetShellStore } from "../../../../test/helpers";

describe("useContractRegions", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("支持全宇宙切换与按星域 ID 独立选中并持久化到 localStorage", () => {
    const { result } = renderHook(() => useContractRegions("Jita"));
    expect(result.current.selectedRegionIds).toEqual([10000002]);

    act(() => {
      result.current.selectUniverseAll();
    });
    expect(result.current.selectedRegionIds).toEqual([]);
    expect(result.current.regionLabel).toBe("contract.region.allUniverse");

    act(() => {
      result.current.selectOnlyRegion(10000043);
    });
    expect(result.current.selectedRegionIds).toEqual([10000043]);
    expect(result.current.currentHubName).toBe("Amarr");
  });
});

describe("useContractData", () => {
  beforeEach(() => {
    resetShellStore();
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("默认开启 filterScam 与高安 0.45；核验拍卖出价后乐观移除 unverified_bid", async () => {
    const seenUrls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      seenUrls.push(url);
      if (url.includes("/api/commerce/contracts/999/bids")) {
        return new Response(
          JSON.stringify({ ok: true, highest_bid: 5_000_000, bid_count: 3 }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/api/commerce/contracts/task-status")) {
        return new Response(JSON.stringify({ busy: false }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/commerce/contracts?")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                contract_id: 999,
                buyout: 0,
                buyer_ask_value: 0,
                instant_net_value: 10_000_000,
                retail_net_value: 12_000_000,
                current_bid: 1_000_000,
                bid_verified: false,
                risk_flags: ["unverified_bid"],
              },
            ],
            counts: { auction: 1, item_exchange: 0, courier: 0 },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() => useContractData());

    await waitFor(() => {
      expect(result.current.items).toHaveLength(1);
    });

    expect(result.current.filterScam).toBe(true);
    expect(result.current.minSecurity).toBeCloseTo(0.45, 2);
    expect(seenUrls.some((u) => u.includes("filter_scam=true") && u.includes("min_security=0.45"))).toBe(true);

    await act(async () => {
      await result.current.verifyAuctionBids(999);
    });

    const updated = result.current.items[0];
    expect(updated.bid_verified).toBe(true);
    expect(updated.current_bid).toBe(5_000_000);
    expect(updated.instant_profit).toBe(5_000_000);
    expect(updated.risk_flags).toEqual([]);
  });

  it("openContractInGame 失败且提供 fallbackIssuer 时自动复制发布者到剪贴板", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText, readText: vi.fn().mockResolvedValue("") },
    });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      if (String(input).includes("/open-in-game")) {
        return new Response(JSON.stringify({ ok: false, code: "missing_scope", message: "no scope" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ items: [], busy: false }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() => useContractData());
    await act(async () => {
      await result.current.openContractInGame(555, "IssuerCorp");
    });

    expect(writeText).toHaveBeenCalledWith("IssuerCorp");
  });
});
