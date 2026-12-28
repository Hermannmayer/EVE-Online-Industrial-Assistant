/**
 * useIndustryActions 与关键载荷回归测试：删除确认、auto-assign-chars 载荷与状态流转失败反馈。
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useIndustryActions } from "../useIndustryActions";
import type { ExtendedPlanRow } from "../../types";
import type { useIndustryDialogs } from "../useIndustryDialogs";
import { useShellStore } from "../../../../stores/useShellStore";
import { resetShellStore } from "../../../../test/helpers";

function makeDialogsMock() {
  return {
    setDecomposeTargets: vi.fn(),
    setParallelTargets: vi.fn(),
    setStartableFillOpen: vi.fn(),
  } as unknown as ReturnType<typeof useIndustryDialogs>;
}

describe("useIndustryActions", () => {
  beforeEach(() => {
    resetShellStore();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("删除计划前弹出确认框，取消时不发 DELETE 请求", async () => {
    const deleteCalls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (init?.method === "DELETE") deleteCalls.push(String(input));
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    const confirmSpy = vi.spyOn(useShellStore.getState(), "openConfirm").mockResolvedValue(false);

    const { result } = renderHook(() =>
      useIndustryActions({
        pushToast: vi.fn(),
        loadPlans: vi.fn(),
        loadBlueprintAuditSummary: vi.fn(),
        loadStartable: vi.fn(),
        startableHangarId: 0,
        startableItems: [],
        plans: [],
        visibleRows: [],
        selectedIds: new Set(),
        clearSelection: vi.fn(),
        editingCell: null,
        setEditingCell: vi.fn(),
        dialogs: makeDialogsMock(),
      })
    );

    await act(async () => {
      await result.current.handleDelete([{ id: 7, product_name: "Caracal" } as ExtendedPlanRow]);
    });

    expect(confirmSpy).toHaveBeenCalledTimes(1);
    expect(deleteCalls).toHaveLength(0);
  });

  it("handleAutoAssignChars 发送 { only_unassigned: true } 并刷新列表", async () => {
    let body: Record<string, unknown> | null = null;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (String(input).includes("/api/industry/plans/auto-assign-chars")) {
        body = JSON.parse(String(init?.body || "{}"));
        return new Response(JSON.stringify({ ok: true, assigned: 3, overflow: 1 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const loadPlans = vi.fn();
    const loadBlueprintAuditSummary = vi.fn();
    const pushToast = vi.fn();

    const { result } = renderHook(() =>
      useIndustryActions({
        pushToast,
        loadPlans,
        loadBlueprintAuditSummary,
        loadStartable: vi.fn(),
        startableHangarId: 0,
        startableItems: [],
        plans: [],
        visibleRows: [],
        selectedIds: new Set(),
        clearSelection: vi.fn(),
        editingCell: null,
        setEditingCell: vi.fn(),
        dialogs: makeDialogsMock(),
      })
    );

    await act(async () => {
      result.current.handleAutoAssignChars();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(body).toEqual({ only_unassigned: true });
    expect(loadPlans).toHaveBeenCalledWith(true);
    expect(loadBlueprintAuditSummary).toHaveBeenCalledTimes(1);
  });

  it("handleStatusAction 被后端拒绝时展示 warning toast", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      return new Response(JSON.stringify({ ok: false, reason: "材料不足" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const pushToast = vi.fn();
    const { result } = renderHook(() =>
      useIndustryActions({
        pushToast,
        loadPlans: vi.fn(),
        loadBlueprintAuditSummary: vi.fn(),
        loadStartable: vi.fn(),
        startableHangarId: 0,
        startableItems: [],
        plans: [],
        visibleRows: [],
        selectedIds: new Set(),
        clearSelection: vi.fn(),
        editingCell: null,
        setEditingCell: vi.fn(),
        dialogs: makeDialogsMock(),
      })
    );

    await act(async () => {
      await result.current.handleStatusAction([{ id: 12, product_name: "Drake" } as ExtendedPlanRow], "start");
    });

    expect(pushToast).toHaveBeenCalledWith(
      expect.any(String),
      "材料不足",
      "warning"
    );
  });
});
