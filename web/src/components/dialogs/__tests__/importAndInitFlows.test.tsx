/**
 * 初始化向导、导入审查控制器与 ESI 导入弹窗回归测试。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import { useInitWizardController } from "../extended/initWizardController";
import { useImportReviewController } from "../storage/useImportReviewController";
import { EsiImportDialog } from "../../../pages/storage/components/EsiImportDialog";
import { resetShellStore } from "../../../test/helpers";

const TEST_HANGARS = [{ id: 1, name: "Main" }];
const TEST_ESI_HANGARS = [{ id: 1, name: "Hangar A" }];

describe("useInitWizardController", () => {
  let originalEs: typeof EventSource;

  beforeEach(() => {
    originalEs = globalThis.EventSource;
    globalThis.EventSource = class {
      url: string;
      addEventListener = vi.fn();
      removeEventListener = vi.fn();
      close = vi.fn();
      constructor(url: string) {
        this.url = url;
      }
    } as unknown as typeof EventSource;
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    globalThis.EventSource = originalEs;
  });

  it("启用时拉取状态并启动 5s 轮询降级", async () => {
    vi.useFakeTimers();
    let statusCalls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/system/init/status")) {
        statusCalls += 1;
        return new Response(
          JSON.stringify({
            running: false,
            esi_ok: true,
            steps: [
              { key: "schema", status: "completed", ready: true, critical: true },
              { key: "items", status: "pending", ready: false, critical: true },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() => useInitWizardController({ enabled: true }));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(50);
    });
    expect(statusCalls).toBe(1);
    expect(result.current.doneCount).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5100);
    });
    expect(statusCalls).toBeGreaterThanOrEqual(2);
  });
});

describe("useImportReviewController", () => {
  beforeEach(() => {
    resetShellStore();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("完成 preview → apply 闭环并调用 onApplied", async () => {
    const onApplied = vi.fn();
    const onOpenChange = vi.fn();
    const captured: { apply?: Record<string, unknown> } = {};

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/inventory/items/import-preview")) {
        return new Response(
          JSON.stringify({
            items: [{ type_id: 34, name: "Tritanium", old_qty: 10, import_qty: 50, new_qty: 60, delta: 50, cost_price: 5 }],
            unmatched: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/api/inventory/items/import-apply")) {
        captured.apply = JSON.parse(String(init?.body || "{}"));
        return new Response(JSON.stringify({ applied: 1, moved: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() =>
      useImportReviewController({
        open: true,
        onOpenChange,
        hangars: TEST_HANGARS,
        defaultHangarId: 1,
        onApplied,
      })
    );

    await act(async () => {
      await result.current.runPreview("Tritanium\t50", "incremental", "Jita", 1);
    });
    expect(result.current.rows).toHaveLength(1);
    expect(result.current.checkedCount).toBe(1);

    await act(async () => {
      await result.current.executeApply();
    });

    expect(captured.apply?.hangar_id).toBe(1);
    expect(onApplied).toHaveBeenCalledTimes(1);
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});

describe("EsiImportDialog", () => {
  beforeEach(() => {
    resetShellStore();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("预览接口返回 { ok: false, error } 时展示诊断错误文案", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/system/esi/status")) {
        return new Response(JSON.stringify({ accounts: [{ character_id: 1001, character_name: "Pilot" }] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/inventory/esi/preview")) {
        return new Response(
          JSON.stringify({ ok: false, error: "missing required scope esi-assets.read_assets.v1" }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(
      <EsiImportDialog
        open={true}
        onOpenChange={vi.fn()}
        kind="items"
        hangars={TEST_ESI_HANGARS}
        defaultHangarId={1}
        onApplied={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText("缺少对应 ESI Scope 授权")).toBeInTheDocument();
      expect(screen.getByText(/esi-assets\.read_assets\.v1/)).toBeInTheDocument();
    });
  });
});
