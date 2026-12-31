/**
 * useEstimatePage 回归测试：parse → recalc → to-plan 错误处理与估价历史 20 条上限。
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

import { useEstimatePage } from "../../estimate/hooks/useEstimatePage";
import { ESTIMATE_HISTORY_LIMIT } from "../../estimate/format";
import { useShellStore } from "../../../stores/useShellStore";
import { resetShellStore } from "../../../test/helpers";

describe("useEstimatePage", () => {
  beforeEach(() => {
    resetShellStore();
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("估价历史上限为 20 条，且 parse → to-plan 失败时展示 error toast", async () => {
    expect(ESTIMATE_HISTORY_LIMIT).toBe(20);

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/estimate/parse")) {
        return new Response(
          JSON.stringify({
            hub: "Jita",
            discount: 1,
            is_player_facility: false,
            items: [{ row_index: 0, matched: true, selected: true, type_id: 34, name: "Tritanium", qty: 100, sell_unit: 5, sell_total: 500, buy_total: 400, refine_value: null }],
            unmatched: [],
            totals: { row_count: 1, matched_count: 1, sell: 500, buy: 400 },
            selected_totals: { row_count: 1, matched_count: 1, sell: 500, buy: 400 },
            refine_failed: 0,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/api/estimate/to-plan")) {
        return new Response("plan server down", { status: 500 });
      }
      return new Response(JSON.stringify({ items: [], names: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() => useEstimatePage());

    await act(async () => {
      await result.current.runParse("Tritanium\t100");
    });

    await waitFor(() => {
      expect(result.current.rows).toHaveLength(1);
      expect(result.current.history).toHaveLength(1);
    });

    await act(async () => {
      await result.current.handleSendToPlan();
    });

    expect(
      useShellStore.getState().toasts.some((t) => t.title === "estimate.toasts.sendToPlanFailTitle" && t.level === "error")
    ).toBe(true);
  });
});
