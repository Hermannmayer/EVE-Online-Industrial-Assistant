/**
 * useStorageActions 回归测试：删除/批量操作异常捕获并弹出 error toast。
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";

const STABLE_T = (key: string) => key;
vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: STABLE_T,
    i18n: { language: "zh-CN", resolvedLanguage: "zh-CN", changeLanguage: vi.fn(), t: STABLE_T },
  }),
  initReactI18next: { type: "3rdParty", init: () => {} },
  Trans: ({ children }: { children: unknown }) => children,
}));

import { useStorageActions } from "../useStorageActions";
import type { StorageData } from "../useStorageData";
import type { InventoryItemRow } from "../../types";
import { useShellStore } from "../../../../stores/useShellStore";
import { resetShellStore } from "../../../../test/helpers";

function makeStorageData(): StorageData {
  return {
    activeTab: "items",
    hangarId: 1,
    hangars: [{ id: 1, name: "Main" }],
    currentHangarLabel: "Main",
    priceSettings: { prod_hub: "Jita" },
    filteredBlueprints: [],
    loadItems: vi.fn().mockResolvedValue(undefined),
    loadBlueprints: vi.fn().mockResolvedValue(undefined),
    loadHangars: vi.fn().mockResolvedValue(undefined),
  } as unknown as StorageData;
}

describe("useStorageActions", () => {
  beforeEach(() => {
    resetShellStore();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("删除物品接口失败时捕获异常并弹出 error toast，不触发刷新", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      return new Response("db locked", { status: 500 });
    });

    const data = makeStorageData();
    const { result } = renderHook(() => useStorageActions(data));
    const confirmSpy = vi.spyOn(useShellStore.getState(), "openConfirm").mockResolvedValue(true);

    await act(async () => {
      await result.current.handleDeleteItems([
        { id: 10, type_id: 34, name: "Tritanium" } as InventoryItemRow,
        { id: 11, type_id: 35, name: "Pyerite" } as InventoryItemRow,
      ]);
    });

    expect(confirmSpy).toHaveBeenCalledWith(expect.objectContaining({ danger: true }));
    expect(data.loadItems).not.toHaveBeenCalled();
    expect(
      useShellStore.getState().toasts.some((t) => t.title === "storage.toasts.deleteFailed" && t.level === "error")
    ).toBe(true);
  });

  it("用户取消删除确认时不发起删除请求", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("ok", { status: 200 }));
    vi.spyOn(useShellStore.getState(), "openConfirm").mockResolvedValue(false);

    const data = makeStorageData();
    const { result } = renderHook(() => useStorageActions(data));

    await act(async () => {
      await result.current.handleDeleteItems([{ id: 10, type_id: 34, name: "Tritanium" } as InventoryItemRow]);
    });

    expect(fetchSpy).not.toHaveBeenCalled();
    expect(data.loadItems).not.toHaveBeenCalled();
  });

  it("保存数量成功时调用 PATCH 并刷新当前机库", async () => {
    let seenBody: Record<string, unknown> | null = null;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (_input, init) => {
      seenBody = JSON.parse(String(init?.body || "{}"));
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const data = makeStorageData();
    const { result } = renderHook(() => useStorageActions(data));

    act(() => {
      result.current.setEditQtyRow({ id: 5, type_id: 34, name: "Tritanium" } as InventoryItemRow);
      result.current.setEditQtyVal(250.7);
    });

    await act(async () => {
      await result.current.handleSaveQty();
    });

    expect(seenBody).toEqual({ quantity: 251 });
    expect(data.loadItems).toHaveBeenCalledWith(1);
    expect(result.current.editQtyRow).toBeNull();
  });
});
