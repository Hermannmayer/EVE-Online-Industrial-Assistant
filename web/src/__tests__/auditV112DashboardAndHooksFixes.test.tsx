/**
 * v1.1.2 审计前端修复回归测试（一）：
 * FinancialDashboardPage / useQueryPage 跳页与轮询竞态、FinancialItemsTab 批次/防抖/部分失败刷新、
 * useHangarSettings 同建筑共享设施草稿同步、useLpStore updater 纯净性。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { FinancialDashboardPage } from "../pages/dashboard/FinancialDashboardPage";
import { FinancialItemsTab } from "../pages/dashboard/components/FinancialItemsTab";
import { useQueryPage } from "../pages/query/hooks/useQueryPage";
import { useHangarSettings } from "../components/dialogs/config/useHangarSettings";
import { useLpStore } from "../pages/monitor/hooks/useLpStore";
import { appQueryClient } from "../lib/queryClient";
import { useShellStore } from "../stores/useShellStore";
import { resetShellStore } from "../test/helpers";

const stableT = (key: string, opts?: Record<string, unknown>) => {
  if (!opts) return key;
  return `${key}:${JSON.stringify(opts)}`;
};
const stableI18n = {
  language: "zh-CN",
  resolvedLanguage: "zh-CN",
  changeLanguage: vi.fn(),
  t: stableT,
};

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: stableT, i18n: stableI18n }),
  initReactI18next: { type: "3rdParty", init: () => {} },
  Trans: ({ children }: { children: unknown }) => children,
}));

const apiGetMock = vi.fn();
const apiSendMock = vi.fn();

vi.mock("../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../lib/api")>("../lib/api");
  return {
    ...actual,
    apiGet: (...args: unknown[]) => apiGetMock(...args),
    apiSend: (...args: unknown[]) => apiSendMock(...args),
  };
});

vi.mock("../pages/dashboard/components/FinancialOverviewTab", () => ({
  FinancialOverviewTab: ({
    overview,
    openOrders,
  }: {
    overview: { kpi?: { net_profit?: number } } | null;
    openOrders: { onSelectItem: (typeId: number, name?: string) => void };
  }) => (
    <div data-testid="mock-overview-tab">
      <span data-testid="overview-profit">{overview?.kpi?.net_profit ?? "none"}</span>
      <button type="button" onClick={() => openOrders.onSelectItem(587, "Rifter")}>
        jump-item-587
      </button>
    </div>
  ),
}));
vi.mock("../pages/dashboard/components/ManualLedgerEntryDialog", () => ({
  ManualLedgerEntryDialog: () => null,
}));
vi.mock("../components/dialogs/config/EsiReconcileWizardDialog", () => ({
  EsiReconcileWizardDialog: () => null,
}));
vi.mock("../components/dialogs/QueryDialogs", () => ({
  OrderChangeDialog: () => null,
}));
vi.mock("../components/onboarding/OnboardingChecklistCard", () => ({
  OnboardingChecklistCard: () => null,
}));
vi.mock("@tanstack/react-virtual", () => ({
  useVirtualizer: ({ count }: { count: number }) => ({
    getTotalSize: () => count * 36,
    getVirtualItems: () =>
      Array.from({ length: count }, (_, index) => ({
        index,
        size: 36,
        start: index * 36,
      })),
  }),
}));

function makeDeferred<T>() {
  let resolve!: (val: T) => void;
  let reject!: (err: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("v1.1.2 frontend audit fixes - dashboard, items, hangars, lpStore", () => {
  beforeEach(() => {
    resetShellStore();
    appQueryClient.clear();
    window.localStorage.clear();
    window.sessionStorage.clear();
    apiGetMock.mockReset();
    apiSendMock.mockReset();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("FinancialDashboardPage.onSelectItem 写入 sessionStorage 并切到 query 页，loadOverview 丢弃过期竞态响应", async () => {
    const firstOverview = makeDeferred<{
      kpi: { net_profit: number };
      owners: Array<{ key: string; label: string }>;
      settings: { fuel_blocks_as_expense: boolean; last_synced_at: string };
      daily_series: Array<unknown>;
    }>();
    const secondOverview = makeDeferred<{
      kpi: { net_profit: number };
      owners: Array<{ key: string; label: string }>;
      settings: { fuel_blocks_as_expense: boolean; last_synced_at: string };
      daily_series: Array<unknown>;
    }>();

    let overviewCall = 0;
    apiGetMock.mockImplementation((url: string) => {
      if (url.startsWith("/api/financial/overview")) {
        overviewCall += 1;
        return overviewCall === 1 ? firstOverview.promise : secondOverview.promise;
      }
      if (url.startsWith("/api/query/dashboard")) {
        return Promise.resolve({
          range_key: "month",
          wallet_balance: 0,
          asset_summary: [],
          buy_orders: [],
          sell_orders: [],
        });
      }
      return Promise.resolve({});
    });

    const setNavSpy = vi.fn();
    useShellStore.setState({ setNav: setNavSpy, activeNav: "dashboard" });

    render(<FinancialDashboardPage active />);

    fireEvent.click(screen.getByText("jump-item-587"));
    expect(window.sessionStorage.getItem("eve_pending_query_type_id")).toBe("587");
    expect(setNavSpy).toHaveBeenCalledWith("query");

    // 切换时间范围触发第二次 loadOverview，后发先至
    const btn7d = screen.getByRole("button", { name: "dashboard.range.7d" });
    fireEvent.click(btn7d);

    await act(async () => {
      secondOverview.resolve({
        kpi: { net_profit: 222 },
        owners: [],
        settings: { fuel_blocks_as_expense: false, last_synced_at: "2027-01-01" },
        daily_series: [{}],
      });
      await Promise.resolve();
    });
    await waitFor(() => {
      expect(screen.getByTestId("overview-profit").textContent).toBe("222");
    });

    // 第一次慢请求随后返回，应被 reqId 守卫丢弃
    await act(async () => {
      firstOverview.resolve({
        kpi: { net_profit: 111 },
        owners: [],
        settings: { fuel_blocks_as_expense: false, last_synced_at: "2027-01-01" },
        daily_series: [{}],
      });
      await Promise.resolve();
    });
    expect(screen.getByTestId("overview-profit").textContent).toBe("222");
  });

  it("useQueryPage(true) 在 activeNav === 'dashboard' 时仍执行 60 秒轮询", async () => {
    vi.useFakeTimers();
    useShellStore.setState({ activeNav: "dashboard" });
    apiGetMock.mockResolvedValue({
      range_key: "month",
      wallet_balance: 1000,
      asset_summary: [],
      buy_orders: [],
      sell_orders: [],
    });

    const { unmount } = renderHook(() => useQueryPage(true));
    await act(async () => {
      await Promise.resolve();
    });
    const initialCalls = apiGetMock.mock.calls.filter(([u]) =>
      String(u).startsWith("/api/query/dashboard")
    ).length;
    expect(initialCalls).toBe(1);

    // 清空缓存以验证 60s 定时器确实再次触发 loadDashboard
    appQueryClient.clear();
    await act(async () => {
      vi.advanceTimersByTime(60_000);
      await Promise.resolve();
    });
    const afterCalls = apiGetMock.mock.calls.filter(([u]) =>
      String(u).startsWith("/api/query/dashboard")
    ).length;
    expect(afterCalls).toBeGreaterThanOrEqual(2);
    unmount();
  });

  it("FinancialItemsTab 切行/切 owner 清空旧批次并防竞态，applyBulkCost 部分失败仍刷新，搜索框防抖", async () => {
    const lotA = makeDeferred<{
      type_id: number;
      market_ref_price: number;
      lots: Array<{ id: number; type_id: number; occurred_at: string; source_kind: string; quantity: number; unit_cost: number; is_ignored: boolean }>;
    }>();
    const lotB = makeDeferred<{
      type_id: number;
      market_ref_price: number;
      lots: Array<{ id: number; type_id: number; occurred_at: string; source_kind: string; quantity: number; unit_cost: number; is_ignored: boolean }>;
    }>();

    const itemsPayload = {
      items: [
        { type_id: 101, name: "Item Alpha", sold_qty: 10, matched_qty: 10, revenue: 1000, cogs: 600, realized_profit: 400, roi_pct: 66.7, on_pool_qty: 0, cost_basis: "fifo", has_estimated: false },
        { type_id: 202, name: "Item Beta", sold_qty: 5, matched_qty: 5, revenue: 500, cogs: 300, realized_profit: 200, roi_pct: 66.7, on_pool_qty: 0, cost_basis: "fifo", has_estimated: false },
      ],
    };

    let lotBCount = 0;
    apiGetMock.mockImplementation((url: string) => {
      if (url.startsWith("/api/financial/items?")) return Promise.resolve(itemsPayload);
      if (url.includes("/api/financial/items/101/lots")) return lotA.promise;
      if (url.includes("/api/financial/items/202/lots")) {
        lotBCount += 1;
        if (lotBCount === 1) return lotB.promise;
        return Promise.resolve({
          type_id: 202,
          market_ref_price: 99,
          lots: [
            { id: 1, type_id: 202, occurred_at: "2027-01-01", source_kind: "buy", quantity: 2, unit_cost: 50, is_ignored: false },
            { id: 2, type_id: 202, occurred_at: "2027-01-02", source_kind: "buy", quantity: 3, unit_cost: 60, is_ignored: false },
          ],
        });
      }
      return Promise.resolve({});
    });

    const onMutated = vi.fn();
    const { rerender } = render(
      <FinancialItemsTab
        owner="all"
        rangeKey="30d"
        excludeInternal
        refreshToken={0}
        onMutated={onMutated}
      />
    );

    await screen.findByText("Item Alpha");
    fireEvent.click(screen.getByText("Item Alpha"));
    fireEvent.click(screen.getByText("Item Beta"));

    // Beta 先返回，随后 Alpha 的慢请求返回不应覆盖 Beta 的批次
    await act(async () => {
      lotB.resolve({
        type_id: 202,
        market_ref_price: 99,
        lots: [
          { id: 1, type_id: 202, occurred_at: "2027-01-01", source_kind: "buy", quantity: 2, unit_cost: 50, is_ignored: false },
          { id: 2, type_id: 202, occurred_at: "2027-01-02", source_kind: "buy", quantity: 3, unit_cost: 60, is_ignored: false },
        ],
      });
      await Promise.resolve();
    });
    await screen.findByText("×2");

    await act(async () => {
      lotA.resolve({
        type_id: 101,
        market_ref_price: 11,
        lots: [
          { id: 99, type_id: 101, occurred_at: "2027-01-01", source_kind: "buy", quantity: 999, unit_cost: 10, is_ignored: false },
        ],
      });
      await Promise.resolve();
    });
    expect(screen.queryByText("×999")).toBeNull();

    // applyBulkCost 第 1 条成功、第 2 条失败，仍应刷新 onMutated
    apiSendMock
      .mockResolvedValueOnce({ ok: true })
      .mockRejectedValueOnce(new Error("boom-on-second"));

    const bulkInput = document.querySelector('input[type="number"][placeholder]') as HTMLInputElement;
    expect(bulkInput).toBeTruthy();
    fireEvent.change(bulkInput, { target: { value: "88" } });
    const applyBtn = bulkInput.parentElement?.querySelector("button");
    expect(applyBtn).toBeTruthy();
    fireEvent.click(applyBtn!);

    await waitFor(() => {
      expect(onMutated).toHaveBeenCalledTimes(1);
    });

    // 切换 owner 时应重新按新 owner 拉取 lots
    rerender(
      <FinancialItemsTab
        owner="char:1"
        rangeKey="30d"
        excludeInternal
        refreshToken={0}
        onMutated={onMutated}
      />
    );
    await waitFor(() => {
      expect(
        apiGetMock.mock.calls.some(([u]) => String(u).includes("/api/financial/items/202/lots?owner=char%3A1"))
      ).toBe(true);
    });

    // 搜索框连续击键在防抖窗口内不发请求
    const callsBeforeType = apiGetMock.mock.calls.filter(([u]) =>
      String(u).startsWith("/api/financial/items?")
    ).length;
    const searchBox = screen.getByRole("textbox");
    fireEvent.change(searchBox, { target: { value: "R" } });
    fireEvent.change(searchBox, { target: { value: "Ri" } });
    fireEvent.change(searchBox, { target: { value: "Rif" } });
    const callsRightAfterType = apiGetMock.mock.calls.filter(([u]) =>
      String(u).startsWith("/api/financial/items?")
    ).length;
    expect(callsRightAfterType).toBe(callsBeforeType);

    await waitFor(() => {
      expect(
        apiGetMock.mock.calls.some(([u]) => String(u).includes("q=Rif"))
      ).toBe(true);
    });
  });

  it("useHangarSettings 修改同建筑共享设施字段时同步兄弟机库草稿，避免串行 PATCH 回退旧值", async () => {
    useShellStore.setState({ activeDialog: "hangar-settings" });
    apiGetMock.mockImplementation((url: string) => {
      if (url === "/api/system/hangars") {
        return Promise.resolve({
          hangars: [
            {
              id: 1,
              name: "Azbel Div1",
              system_id: 30000142,
              system_name: "Jita",
              facility_type: "raitaru",
              facility_tax: 1.5,
              rigs: [37178],
              esi_binding: { mode: "corp", location_id: 1035466617946, division: "CorpSAG1" },
            },
            {
              id: 2,
              name: "Azbel Div2",
              system_id: 30000142,
              system_name: "Jita",
              facility_type: "raitaru",
              facility_tax: 1.5,
              rigs: [37178],
              esi_binding: { mode: "corp", location_id: 1035466617946, division: "CorpSAG2" },
            },
            {
              id: 3,
              name: "Manual Hangar",
              system_id: 30002187,
              system_name: "Amarr",
              facility_type: "npc",
              facility_tax: null,
              rigs: [],
              esi_binding: { mode: "manual" },
            },
          ],
          defaults: {},
        });
      }
      return Promise.resolve({ accounts: [], items: [] });
    });
    apiSendMock.mockResolvedValue({ ok: true });

    const { result } = renderHook(() => useHangarSettings());
    await waitFor(() => {
      expect(result.current.hangars.length).toBe(3);
    });

    // 同时编辑同建筑机库 1（改名）和机库 2（改设施类型与税率）
    act(() => {
      result.current.patchDraft(1, { name: "Azbel Div1 Renamed" });
      result.current.patchDraft(2, {
        facility_type: "azbel",
        tax_follow_default: false,
        tax_value: 2.5,
        rigs: [43704],
        system_id: 30000144,
        system_name: "Perimeter",
      });
    });

    // 兄弟机库 1 草稿已同步最新设施字段，无 location_id 的机库 3 不受影响
    expect(result.current.drafts[1].facility_type).toBe("azbel");
    expect(result.current.drafts[1].tax_value).toBe(2.5);
    expect(result.current.drafts[1].rigs).toEqual([43704]);
    expect(result.current.drafts[1].system_id).toBe(30000144);
    expect(result.current.drafts[3].facility_type).toBe("npc");

    await act(async () => {
      await result.current.saveAll();
    });

    const patchCalls = apiSendMock.mock.calls.filter(([m]) => m === "PATCH");
    expect(patchCalls).toHaveLength(2);
    for (const [, , body] of patchCalls) {
      expect((body as { facility_type: string }).facility_type).toBe("azbel");
      expect((body as { facility_tax: number }).facility_tax).toBe(2.5);
      expect((body as { rigs: number[] }).rigs).toEqual([43704]);
    }
  });

  it("useLpStore.toggleFavCorp 在 StrictMode 下不重复触发持久化与 Toast 副作用", async () => {
    apiGetMock.mockResolvedValue({
      synced: true,
      updated_at: null,
      items: [],
      total: 0,
      factions: [],
      corps: [],
    });
    const pushToastSpy = vi.fn();
    useShellStore.setState({ pushToast: pushToastSpy });

    const wrapper: React.FC<{ children: React.ReactNode }> = ({ children }) => (
      <React.StrictMode>{children}</React.StrictMode>
    );
    const { result } = renderHook(
      () => useLpStore({ regionId: 10000002, isActive: false }),
      { wrapper }
    );

    act(() => {
      result.current.toggleFavCorp("Caldari Navy");
    });

    expect(result.current.favoriteCorps).toEqual(["Caldari Navy"]);
    expect(JSON.parse(window.localStorage.getItem("rhine_lp_fav_corps") || "[]")).toEqual(["Caldari Navy"]);
    expect(pushToastSpy).toHaveBeenCalledTimes(1);

    act(() => {
      result.current.toggleFavCorp("Caldari Navy");
    });
    expect(result.current.favoriteCorps).toEqual([]);
    expect(pushToastSpy).toHaveBeenCalledTimes(2);
  });
});
