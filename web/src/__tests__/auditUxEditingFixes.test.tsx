/**
 * AUD 审计修复核心回归测试：确认框危险焦点、IME 拦截、RhineDataTable updater 纯净性、
 * AI 用量格式化、HTML 转义、CSV Blob 导出路径与竞态/防重守卫。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import i18n from "../i18n";
import { isImeEnter, isPlainEnter } from "../lib/ime";
import { escapeHtml } from "../lib/themeColor";
import { formatUsageText } from "../components/ai/chat/helpers";
import { RhineConfirmHost } from "../components/ui/RhineConfirmHost";
import { RhineDataTable } from "../components/table/RhineDataTable";
import { FinancialDashboardPage } from "../pages/dashboard/FinancialDashboardPage";
import { invalidateQueriesForPath, appQueryClient } from "../lib/queryClient";
import { useShellStore } from "../stores/useShellStore";
import { useWatchlistData } from "../pages/monitor/hooks/useWatchlistData";
import { useAiChatActions } from "../components/ai/chat/useAiChatActions";
import type { AiChatState } from "../components/ai/chat/useAiChatState";
import { resetShellStore } from "../test/helpers";

vi.mock("../pages/dashboard/components/FinancialOverviewTab", () => ({
  FinancialOverviewTab: () => <div data-testid="mock-overview-tab" />,
}));
vi.mock("../pages/dashboard/components/FinancialItemsTab", () => ({
  FinancialItemsTab: () => <div data-testid="mock-items-tab" />,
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

describe("AUD UX/Editing/Data regression fixes", () => {
  beforeEach(() => {
    resetShellStore();
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("RhineConfirmHost 在 danger=true 时默认聚焦取消按钮", async () => {
    render(<RhineConfirmHost />);

    let promise: Promise<boolean>;
    act(() => {
      promise = useShellStore.getState().openConfirm({
        title: "危险操作",
        message: "确认删除？",
        confirmText: "删除",
        cancelText: "取消",
        danger: true,
      });
    });

    const cancelBtn = await screen.findByRole("button", { name: "取消" });
    expect(cancelBtn).toHaveAttribute("data-rhine-cancel");
    expect(cancelBtn).toHaveFocus();

    fireEvent.click(cancelBtn);
    await expect(promise!).resolves.toBe(false);
  });

  it("isImeEnter 准确拦截 isComposing 与 keyCode=229", () => {
    const composing = { key: "Enter", nativeEvent: { isComposing: true }, keyCode: 13 } as React.KeyboardEvent;
    const code229 = { key: "Enter", nativeEvent: { isComposing: false }, keyCode: 229 } as React.KeyboardEvent;
    const plain = { key: "Enter", nativeEvent: { isComposing: false }, keyCode: 13 } as React.KeyboardEvent;
    expect(isImeEnter(composing)).toBe(true);
    expect(isImeEnter(code229)).toBe(true);
    expect(isImeEnter(plain)).toBe(false);
    expect(isPlainEnter(plain)).toBe(true);
    expect(isPlainEnter(composing)).toBe(false);
  });

  it("formatUsageText 有数值字段时优先走 i18n 模板而非中文 usage_text", () => {
    const fakeT = ((key: string, opts?: Record<string, unknown>) =>
      `${key}:${JSON.stringify(opts ?? {})}`) as unknown as typeof i18n.t;
    const out = formatUsageText(
      { today_calls: 3, today_tokens: 1500, today_cost: 0.1234, usage_text: "今日 3 次 · 1.5K tok" },
      fakeT
    );
    expect(out).toContain("common.ai.usage.line");
    expect(out).not.toContain("今日");

    const fallback = formatUsageText({ usage_text: "Legacy summary" }, fakeT);
    expect(fallback).toBe("Legacy summary");
  });

  it("escapeHtml 转义 tooltip 中潜在 HTML 字符", () => {
    expect(escapeHtml(`<img src=x onerror="alert('1')">`)).toBe(
      "&lt;img src=x onerror=&quot;alert(&#39;1&#39;)&quot;&gt;"
    );
  });

  it("RhineDataTable 排序持久化在 updater 之外执行且不触发重复写", () => {
    const setUiLayout = vi.fn();
    useShellStore.setState({ setUiLayout });
    render(
      <RhineDataTable
        persistKey="test_sort_pure"
        data={[
          { id: "1", name: "Beta", price: 10 },
          { id: "2", name: "Alpha", price: 20 },
        ]}
        columns={[
          { accessorKey: "name", header: "Name" },
          { accessorKey: "price", header: "Price", meta: { numeric: true } },
        ]}
      />
    );

    const priceHeader = screen.getByText("Price");
    fireEvent.click(priceHeader);

    const sortCalls = setUiLayout.mock.calls.filter(([k]) => k === "test_sort_pure.sort");
    expect(sortCalls).toHaveLength(1);
    expect(sortCalls[0][1]).toEqual([{ id: "price", desc: true }]);
  });

  it("FinancialDashboardPage CSV 导出走 fetch Blob 下载且不调用 window.open", async () => {
    const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);
    const createObjectUrl = vi.fn(() => "blob:mock-csv");
    const revokeObjectUrl = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { value: createObjectUrl, configurable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: revokeObjectUrl, configurable: true });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/financial/export.csv")) {
        return new Response("item,profit\nTrit,100", {
          status: 200,
          headers: { "Content-Type": "text/csv" },
        });
      }
      if (url.includes("/api/financial/overview")) {
        return new Response(
          JSON.stringify({
            esi_configured: true,
            owners: [],
            settings: { fuel_blocks_as_expense: false },
            kpi: {},
            daily_series: [],
            expense_breakdown: {},
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({}), { status: 200, headers: { "Content-Type": "application/json" } });
    });

    render(<FinancialDashboardPage active />);
    const exportBtn = await screen.findByRole("button", { name: /dashboard\.exportCsv|Export CSV|导出 CSV/ });
    fireEvent.click(exportBtn);

    await waitFor(() => {
      expect(createObjectUrl).toHaveBeenCalledTimes(1);
      expect(clickSpy).toHaveBeenCalledTimes(1);
    });
    expect(openSpy).not.toHaveBeenCalled();
  });

  it("invalidateQueriesForPath 覆盖 /api/ai/ 与 /api/financial/", () => {
    const spy = vi.spyOn(appQueryClient, "invalidateQueries").mockResolvedValue();
    invalidateQueriesForPath("/api/ai/sessions/1");
    invalidateQueriesForPath("/api/financial/manual-entry");
    expect(spy).toHaveBeenCalledWith({ queryKey: ["ai"] });
    expect(spy).toHaveBeenCalledWith({ queryKey: ["financial"] });
    expect(spy).toHaveBeenCalledWith({ queryKey: ["query"] });
  });

  it("useWatchlistData 丢弃过期详情响应防止竞态覆盖", async () => {
    let resolveFirst!: (val: Response) => void;
    let resolveSecond!: (val: Response) => void;
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/pulse/watchlist/1/detail")) {
        return new Promise((res) => {
          resolveFirst = res;
        });
      }
      if (url.includes("/api/pulse/watchlist/2/detail")) {
        return new Promise((res) => {
          resolveSecond = res;
        });
      }
      if (url.includes("/api/pulse/watchlist?")) {
        return Promise.resolve(
          new Response(JSON.stringify({ items: [{ id: 1, name: "Item1" }, { id: 2, name: "Item2" }], total: 2 }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify({ count: 0, threshold_count: 0, alerts: [], summary: "" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    });

    const pushToast = vi.fn();
    appQueryClient.clear();
    const { result } = renderHook(() => useWatchlistData({ pushToast, sseVersion: 0, active: false }));
    await waitFor(() => expect(result.current.selectedId).toBe(1), { timeout: 2000 });
    await waitFor(() => expect(typeof resolveFirst).toBe("function"), { timeout: 2000 });

    act(() => {
      void result.current.loadDetail(2, 90, true, true);
    });
    await waitFor(() => expect(typeof resolveSecond).toBe("function"), { timeout: 2000 });
    await act(async () => {
      resolveSecond(
        new Response(JSON.stringify({ item: { id: 2, name: "Item2" }, candles: [], ref_lines: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
      await Promise.resolve();
    });
    await act(async () => {
      resolveFirst(
        new Response(JSON.stringify({ item: { id: 1, name: "Item1" }, candles: [], ref_lines: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
      await Promise.resolve();
    });

    await waitFor(() => {
      expect(result.current.detail?.item?.id).toBe(2);
    }, { timeout: 2000 });
  });

  it("useAiChatActions 支持 app_control 空 items 提交且 can_undo=false 隐藏 undoToken", async () => {
    const pushToast = vi.fn();
    let capturedBody: Record<string, unknown> = {};
    const setAppliedUndoMap = vi.fn();

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (String(input).includes("/api/ai/proposals/apply")) {
        capturedBody = JSON.parse(String(init?.body || "{}")) as Record<string, unknown>;
        return new Response(
          JSON.stringify({ ok: true, kind: "app_control", can_undo: false, undo_token: "ignored", note: "Switched" }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({}), { status: 200, headers: { "Content-Type": "application/json" } });
    });

    const mockState = {
      running: false,
      runningBySession: {},
      runningBySessionRef: { current: {} },
      messagesBySession: {},
      activeSessionId: "s1",
      setActiveSessionId: vi.fn(),
      setSessions: vi.fn(),
      setSessionMessages: vi.fn(),
      messages: [],
      setMessages: vi.fn(),
      clearUnreadDone: vi.fn(),
      compacting: false,
      setCompacting: vi.fn(),
      setBannerDismissed: vi.fn(),
      setStatusText: vi.fn(),
      setPastedImage: vi.fn(),
      supportsImage: true,
      proposals: {
        p_ctrl: { pid: "p_ctrl", kind: "app_control", title: "Open Settings", items: [] },
      },
      proposalDrafts: {},
      appliedUndoMap: {},
      setAppliedUndoMap,
      setProposalDrafts: vi.fn(),
      clearAllProposals: vi.fn(),
      loadSessions: vi.fn(),
      loadUsage: vi.fn(),
    } as unknown as AiChatState;

    const { result } = renderHook(() =>
      useAiChatActions({ state: mockState, stopStream: vi.fn(), pushToast })
    );

    await act(async () => {
      await result.current.handleApplyProposal("p_ctrl");
    });

    expect(capturedBody.pid).toBe("p_ctrl");
    expect(setAppliedUndoMap).toHaveBeenCalledTimes(1);
    const updater = setAppliedUndoMap.mock.calls[0][0] as (prev: Record<string, unknown>) => Record<string, { undoToken?: string }>;
    expect(updater({}).p_ctrl?.undoToken).toBeUndefined();
  });
});
