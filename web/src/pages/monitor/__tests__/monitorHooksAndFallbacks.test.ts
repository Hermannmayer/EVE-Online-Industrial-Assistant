/**
 * useLpStore 回归测试：/api/system/hangars 失败自动降级 /api/inventory/hangars 与 bpc-gaps 去星号。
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

import { useLpStore } from "../hooks/useLpStore";
import type { LpRow } from "../types/lpStore";
import { resetShellStore } from "../../../test/helpers";

describe("useLpStore", () => {
  beforeEach(() => {
    resetShellStore();
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("/api/system/hangars 失败时自动降级到 /api/inventory/hangars，并对 bpc-gaps multibuy 去星号", async () => {
    const calledUrls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      calledUrls.push(url);
      if (url.includes("/api/system/hangars")) {
        return new Response("err", { status: 500 });
      }
      if (url.includes("/api/inventory/hangars")) {
        return new Response(JSON.stringify({ items: [{ id: 9, name: "Fallback Hangar" }] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/pulse/lp/42/bpc-gaps")) {
        return new Response(
          JSON.stringify({ multibuy_text: "Tritanium* 100\nPyerite** 50" }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(
        JSON.stringify({ synced: true, items: [], total: 0, factions: [], corps: [] }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    const { result } = renderHook(() => useLpStore({ regionId: 10000002 }));

    await waitFor(() => {
      expect(result.current.hangars).toEqual([{ id: 9, name: "Fallback Hangar" }]);
    });
    expect(calledUrls.some((u) => u.includes("/api/system/hangars"))).toBe(true);
    expect(calledUrls.some((u) => u.includes("/api/inventory/hangars"))).toBe(true);

    act(() => {
      result.current.openBpcPanel({ offer_id: 42, name: "Test BPC", quantity: 1 } as LpRow);
    });

    await waitFor(() => {
      expect(result.current.cleanMultibuy).toBe("Tritanium 100\nPyerite 50");
    });
  });
});
