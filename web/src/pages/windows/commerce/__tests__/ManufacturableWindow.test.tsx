import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, waitFor, screen, fireEvent } from "@testing-library/react";
import { ManufacturableWindow } from "../ManufacturableWindow";
import { resetMfgCacheForTest } from "../manufacturable/mfgCache";
import * as api from "../../../../lib/api";

describe("ManufacturableWindow caching, abort and single mount query (Batch 1.2 & 1.4)", () => {
  beforeEach(() => {
    resetMfgCacheForTest();
    window.localStorage.clear();
  });

  it("issues exactly 1 POST query on initial mount, hits cache on remount, and bypasses cache on force refresh", async () => {
    const postCalls: Record<string, unknown>[] = [];
    vi.spyOn(api, "apiGet").mockImplementation(async (path: string) => {
      if (path.startsWith("/api/query/market-tree")) {
        return {
          nodes: [{ id: 4, name: "Ships", depth: 0, counts: { all: 12 } }],
          categories: [{ key: "all", label: "All" }],
        };
      }
      if (path === "/api/system/characters") {
        return { names: ["main"] };
      }
      return {};
    });

    vi.spyOn(api, "apiSend").mockImplementation(async (_m, path: string, body?: unknown) => {
      if (path === "/api/query/manufacturable") {
        postCalls.push(body as Record<string, unknown>);
        return {
          hub: "Jita",
          items: [
            {
              type_id: 587,
              icon_url: "",
              zh_name: "裂谷级",
              en_name: "Rifter",
              buy_price: 100,
              sell_price: 200,
              cost_per_unit: 80,
              revenue_per_unit: 190,
              profit_per_unit: 110,
              profit_per_run: 110,
              runs_per_day: 2.5,
              daily_order_count: 10,
              daily_volume: 50,
              status: "",
              status_text: "",
              margin_pct: 50,
              isk_per_hour: 1000,
              score: 80,
            },
          ],
          count: 1,
          total_matched: 1,
          has_any_prices: true,
          history_missing: false,
          history_stale: false,
          cached: false,
        };
      }
      return {};
    });

    const { unmount } = render(<ManufacturableWindow embedded />);
    await waitFor(() => {
      expect(postCalls.length).toBe(1);
    });
    expect(screen.getByText("12")).toBeInTheDocument();

    unmount();

    render(<ManufacturableWindow embedded />);
    await waitFor(() => {
      expect(screen.getByTestId("mfg-result-badge")).toHaveTextContent(/badgeCache/);
    });
    expect(postCalls.length).toBe(1);

    fireEvent.click(screen.getByRole("button", { name: "windows.commerce.mfg.toolbar.forceRefresh" }));
    await waitFor(() => {
      expect(postCalls.length).toBe(2);
    });
    expect(postCalls[1]?.force_refresh).toBe(true);
  });
});
