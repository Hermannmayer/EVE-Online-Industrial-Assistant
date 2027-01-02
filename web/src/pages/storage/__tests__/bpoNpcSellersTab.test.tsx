/** 仓库管理 → 原图 NPC 采购三栏分类树视图交互与竞态回归测试。 */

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
import { BpoNpcSellersTab } from "../components/BpoNpcSellersTab";

function deferred<T>() {
  let resolve!: (val: T) => void;
  let reject!: (err: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("BpoNpcSellersTab 三栏分类树交互", () => {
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

  it("支持点击 EVE 分类树过滤、仅看未拥有筛选、军团徽章过滤空间站与竞态丢弃", async () => {
    const firstListReq = deferred<Record<string, unknown>>();
    let sellersCalls = 0;

    mockApiGet.mockImplementation((url: string) => {
      if (url === "/api/query/bpo-npc-tree") {
        return Promise.resolve({
          total_bpos: 1772,
          uncategorized_count: 0,
          nodes: [
            {
              market_group_id: 204,
              parent_group_id: null,
              name: "舰船",
              en_name: "Ships",
              count: 123,
              depth: 0,
              has_children: false,
            },
          ],
        });
      }
      if (url.startsWith("/api/query/bpo-npc-sellers?")) {
        sellersCalls += 1;
        if (sellersCalls === 1) return firstListReq.promise;
        if (url.includes("market_group_id=204")) {
          return Promise.resolve({
            origin_system_id: 30000142,
            origin_system_name: "Jita",
            total: 2,
            items: [
              {
                type_id: 688,
                name: "渡鸦级蓝图",
                en_name: "Raven Blueprint",
                base_price: 8795138,
                corp_count: 2,
                market_group_id: 204,
                owned_in_hangar: true,
                icon_url: "/api/icons/688.png",
              },
              {
                type_id: 967,
                name: "加达里穿梭机蓝图",
                en_name: "Caldari Shuttle Blueprint",
                base_price: 50000,
                corp_count: 1,
                market_group_id: 204,
                owned_in_hangar: false,
                icon_url: "/api/icons/967.png",
              },
            ],
            selected: {
              type_id: 688,
              name: "渡鸦级蓝图",
              en_name: "Raven Blueprint",
              base_price: 8795138,
              market_group_id: 204,
              owned_in_hangar: true,
              icon_url: "/api/icons/688.png",
              corp_count: 2,
              total_stations: 2,
              highsec_stations: 2,
              corps: [
                { corp_id: 1000035, corp_name: "加达里海军", en_corp_name: "Caldari Navy", station_count: 1 },
                { corp_id: 1000002, corp_name: "CBD公司", en_corp_name: "CBD Corporation", station_count: 1 },
              ],
              stations: [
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
                  station_id: 60000004,
                  station_name: "Perimeter - CBD Storage",
                  solar_system_id: 30000144,
                  solar_system_name: "Perimeter",
                  security: 0.9,
                  security_band: "highsec",
                  region_id: 10000002,
                  region_name: "伏尔戈",
                  corp_id: 1000002,
                  corp_name: "CBD公司",
                  highsec_jumps: 1,
                  shortest_jumps: 1,
                },
              ],
            },
          });
        }
      }
      return Promise.reject(new Error(`unexpected url: ${url}`));
    });

    render(<BpoNpcSellersTab hangarId={10} />);

    // 分类树加载后点击「舰船」
    const shipsNode = await screen.findByText("舰船");
    fireEvent.click(shipsNode);

    await waitFor(() => {
      expect(screen.getByText("渡鸦级蓝图")).toBeTruthy();
      expect(screen.getByText("加达里穿梭机蓝图")).toBeTruthy();
      expect(screen.getByText("Perimeter - CBD Storage")).toBeTruthy();
    });

    // 迟到的首轮全量请求不得覆盖当前「舰船」分类结果
    firstListReq.resolve({
      origin_system_id: 30000142,
      origin_system_name: "Jita",
      total: 1,
      items: [
        {
          type_id: 99999,
          name: "过期全量原图",
          en_name: "Stale BPO",
          base_price: 10,
          corp_count: 1,
          owned_in_hangar: false,
          icon_url: "/api/icons/99999.png",
        },
      ],
      selected: null,
    });
    await waitFor(() => {
      expect(screen.queryByText("过期全量原图")).toBeNull();
    });

    // 点击「仅看未拥有」隐藏已有 BPO「渡鸦级蓝图」
    fireEvent.click(screen.getByText("storage.bpoNpc.onlyUnowned"));
    expect(screen.queryByText("渡鸦级蓝图")).toBeNull();
    expect(screen.getByText("加达里穿梭机蓝图")).toBeTruthy();

    // 点击军团徽章过滤仅看 CBD公司 的空间站
    fireEvent.click(screen.getByText("CBD公司 (1)"));
    expect(screen.queryByText("Jita IV - Moon 4 - Caldari Navy Assembly Plant")).toBeNull();
    expect(screen.getByText("Perimeter - CBD Storage")).toBeTruthy();
  });
});
