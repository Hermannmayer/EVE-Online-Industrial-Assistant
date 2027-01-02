/** LP 兑换空间站弹窗（LpCorpStationsDialog）交互回归测试。 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { TFunction } from "i18next";

const STABLE_T = ((key: string, opts?: Record<string, unknown>) => {
  if (!opts) return key;
  const suffix = Object.entries(opts)
    .map(([k, v]) => `${k}=${String(v)}`)
    .join(",");
  return `${key}(${suffix})`;
}) as unknown as TFunction;

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: STABLE_T,
    i18n: { language: "zh-CN", resolvedLanguage: "zh-CN", changeLanguage: vi.fn(), t: STABLE_T },
  }),
  initReactI18next: { type: "3rdParty", init: () => {} },
  Trans: ({ children }: { children: unknown }) => children,
}));

const mockCopyToClipboard = vi.fn().mockResolvedValue(true);
vi.mock("../../../lib/desktop", () => ({
  copyToClipboard: (...args: unknown[]) => mockCopyToClipboard(...args),
}));

const mockApiGet = vi.fn();
vi.mock("../../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api");
  return {
    ...actual,
    apiGet: (...args: unknown[]) => mockApiGet(...args),
  };
});

import { mockVirtualizerMeasurements } from "../../../test/helpers";
import { useShellStore } from "../../../stores/useShellStore";
import { LpStorePane } from "../LpStorePane";

describe("LP 兑换空间站居中弹窗交互", () => {
  beforeEach(() => {
    mockVirtualizerMeasurements(800, 1200);
    Object.defineProperty(HTMLElement.prototype, "clientHeight", { configurable: true, value: 800 });
    Object.defineProperty(HTMLElement.prototype, "scrollHeight", { configurable: true, value: 800 });
    mockApiGet.mockReset();
    mockCopyToClipboard.mockReset();
    useShellStore.setState({ toasts: [] });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("点击兑换地点弹出模态弹窗、支持仅看高安过滤并可点击复制站名", async () => {
    mockApiGet.mockImplementation(async (url: string) => {
      if (url.startsWith("/api/system/hangars")) return { hangars: [] };
      if (url.startsWith("/api/pulse/lp?")) {
        return {
          synced: true,
          updated_at: "2027-01-02T12:00:00Z",
          sales_tax_pct: 3.37,
          broker_fee_pct: 1.5,
          total: 1,
          factions: [{ faction: "加达里合众国", offer_count: 1, best_isk_per_lp: 1500 }],
          corps: [
            {
              corp_id: 1000035,
              corp_name: "加达里海军",
              faction: "加达里合众国",
              offer_count: 1,
              best_isk_per_lp: 1500,
            },
          ],
          items: [
            {
              corp_id: 1000035,
              corp_name: "加达里海军",
              faction: "加达里合众国",
              offer_id: 101,
              type_id: 24690,
              name: "加达里海军弹道控制系统",
              offer_type: "item",
              quantity: 1,
              lp_cost: 60000,
              isk_cost: 60000000,
              sell_price: 150000000,
              buy_price: 140000000,
              net_profit: 85000000,
              daily_isk_30d: 500000000,
              daily_vol_30d: 3.2,
              isk_per_lp: 1416,
              instant_isk_per_lp: 1300,
              order_isk_per_lp: 1416,
              liquidity_score: 88,
              reliable: true,
            },
          ],
        };
      }
      if (url.startsWith("/api/pulse/lp/corp-stations?")) {
        const hsOnly = url.includes("highsec_only=true");
        return {
          corp_id: 1000035,
          corp_name: "加达里海军",
          en_corp_name: "Caldari Navy",
          origin_system_id: 30000142,
          origin_system_name: "Jita",
          total_stations: 2,
          highsec_stations: 1,
          stations: hsOnly
            ? [
                {
                  station_id: 60003760,
                  station_name: "Jita IV - Moon 4 - Caldari Navy Assembly Plant",
                  solar_system_id: 30000142,
                  solar_system_name: "Jita",
                  security: 0.95,
                  security_band: "highsec",
                  region_id: 10000002,
                  region_name: "伏尔戈",
                  corp_id: 1000035,
                  corp_name: "加达里海军",
                  highsec_jumps: 0,
                  shortest_jumps: 0,
                },
              ]
            : [
                {
                  station_id: 60003760,
                  station_name: "Jita IV - Moon 4 - Caldari Navy Assembly Plant",
                  solar_system_id: 30000142,
                  solar_system_name: "Jita",
                  security: 0.95,
                  security_band: "highsec",
                  region_id: 10000002,
                  region_name: "伏尔戈",
                  corp_id: 1000035,
                  corp_name: "加达里海军",
                  highsec_jumps: 0,
                  shortest_jumps: 0,
                },
                {
                  station_id: 60003762,
                  station_name: "Tama - Caldari Navy Outpost",
                  solar_system_id: 30045344,
                  solar_system_name: "Tama",
                  security: 0.28,
                  security_band: "lowsec",
                  region_id: 10000069,
                  region_name: "黑渊",
                  corp_id: 1000035,
                  corp_name: "加达里海军",
                  highsec_jumps: null,
                  shortest_jumps: 3,
                },
              ],
        };
      }
      throw new Error(`unexpected url: ${url}`);
    });

    render(<LpStorePane regionId={10000002} isActive />);

    const stationBtn = await screen.findByText("monitor.lp.exchangeStationsShort");
    fireEvent.click(stationBtn);

    // 确认弹出真正的 dialog，而不是底部被裁切的卡片
    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeTruthy();
      expect(screen.getByText("Jita IV - Moon 4 - Caldari Navy Assembly Plant")).toBeTruthy();
      expect(screen.getByText("Tama - Caldari Navy Outpost")).toBeTruthy();
    });

    // 切换仅看高安后低安空间站消失
    fireEvent.click(screen.getByText("monitor.lp.highsecOnly"));
    await waitFor(() => {
      expect(screen.queryByText("Tama - Caldari Navy Outpost")).toBeNull();
      expect(screen.getByText("Jita IV - Moon 4 - Caldari Navy Assembly Plant")).toBeTruthy();
    });

    // 点击空间站名复制到剪贴板并弹出成功 Toast
    fireEvent.click(screen.getByText("Jita IV - Moon 4 - Caldari Navy Assembly Plant"));
    expect(mockCopyToClipboard).toHaveBeenCalledWith("Jita IV - Moon 4 - Caldari Navy Assembly Plant");
    expect(useShellStore.getState().toasts.some((item) => item.title === "monitor.lp.copiedStationTitle")).toBe(true);
  });
});
