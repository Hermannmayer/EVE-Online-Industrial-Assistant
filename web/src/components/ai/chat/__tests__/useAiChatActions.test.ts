/**
 * useAiChatActions 会话删除确认、提案 apply/undo/multibuy 载荷与超限图片拦截回归测试。
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import type { ChangeEvent } from "react";
import { useAiChatState } from "../useAiChatState";
import { useAiChatActions } from "../useAiChatActions";
import { MAX_IMAGE_BYTES } from "../constants";
import { useShellStore } from "../../../../stores/useShellStore";
import { resetShellStore } from "../../../../test/helpers";

describe("useAiChatActions", () => {
  beforeEach(() => {
    resetShellStore();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("删除会话前弹出确认框，取消时不发 DELETE 请求", async () => {
    const deleteCalls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (init?.method === "DELETE") deleteCalls.push(url);
      return new Response(
        JSON.stringify({ items: [], configured: true, model: "m", supports_image: true }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    const openConfirmSpy = vi.spyOn(useShellStore.getState(), "openConfirm").mockResolvedValue(false);

    const { result } = renderHook(() => {
      const state = useAiChatState({ aiOpen: true, settingsChangedVer: 0 });
      const actions = useAiChatActions({ state, stopStream: vi.fn(), pushToast: vi.fn() });
      return { state, actions };
    });

    await act(async () => {
      await result.current.actions.handleDeleteSessionById("s-del");
    });

    expect(openConfirmSpy).toHaveBeenCalledTimes(1);
    expect(deleteCalls).toHaveLength(0);
  });

  it("提案 apply / undo / multibuy 提交正确的 indices、overrides 与 undo_token", async () => {
    const sent: Array<{ url: string; method?: string; body: Record<string, unknown> }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (init?.method === "POST") {
        sent.push({
          url,
          method: init.method,
          body: JSON.parse(String(init.body || "{}")),
        });
      }
      if (url.includes("/api/ai/proposals/apply")) {
        return new Response(
          JSON.stringify({ ok: true, kind: "build", undo_token: "ut-123", note: "已应用" }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/api/ai/proposals/undo")) {
        return new Response(JSON.stringify({ ok: true, message: "已撤销" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/ai/proposals/multibuy")) {
        return new Response(JSON.stringify({ text: "Tritanium 100" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(
        JSON.stringify({ items: [], configured: true, model: "m", supports_image: true }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    const pushToast = vi.fn();
    const { result } = renderHook(() => {
      const state = useAiChatState({ aiOpen: true, settingsChangedVer: 0 });
      const actions = useAiChatActions({ state, stopStream: vi.fn(), pushToast });
      return { state, actions };
    });

    act(() => {
      result.current.state.upsertProposal({
        pid: "p-1",
        proposal_id: "p-1",
        kind: "build",
        items: [{ name: "Tritanium", runs: 2 }, { name: "Pyerite", runs: 5 }],
      });
    });
    act(() => {
      result.current.actions.updateProposalDraft("p-1", (cur) => ({
        ...cur,
        checked: { 0: true, 1: false },
        runOverrides: { 0: 10 },
      }));
    });

    await act(async () => {
      await result.current.actions.handleApplyProposal("p-1");
    });

    const applyReq = sent.find((x) => x.url.includes("/api/ai/proposals/apply"));
    expect(applyReq?.body.indices).toEqual([0]);
    expect(applyReq?.body.overrides).toEqual({ "0": { runs: 10 } });
    expect(result.current.state.appliedUndoMap["p-1"]?.undoToken).toBe("ut-123");

    await act(async () => {
      await result.current.actions.handleUndoProposal("p-1");
    });
    const undoReq = sent.find((x) => x.url.includes("/api/ai/proposals/undo"));
    expect(undoReq?.body).toEqual({ undo_token: "ut-123" });

    await act(async () => {
      await result.current.actions.handleCopyMultibuy("p-1");
    });
    const mbReq = sent.find((x) => x.url.includes("/api/ai/proposals/multibuy"));
    expect(mbReq?.body.indices).toEqual([0]);
  });

  it("选择超过 MAX_IMAGE_BYTES 的图片时拦截并弹出 warning toast", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      return new Response(
        JSON.stringify({ items: [], configured: true, model: "m", supports_image: true }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    const pushToast = vi.fn();
    const { result } = renderHook(() => {
      const state = useAiChatState({ aiOpen: true, settingsChangedVer: 0 });
      const actions = useAiChatActions({ state, stopStream: vi.fn(), pushToast });
      return { state, actions };
    });

    act(() => {
      result.current.state.setSupportsImage(true);
    });

    const bigFile = new File([new Uint8Array(10)], "big.png", { type: "image/png" });
    Object.defineProperty(bigFile, "size", { value: MAX_IMAGE_BYTES + 1 });

    act(() => {
      result.current.actions.handlePickImage({
        target: { files: [bigFile], value: "big.png" },
      } as unknown as ChangeEvent<HTMLInputElement>);
    });

    expect(result.current.state.pastedImage).toBeNull();
    expect(pushToast).toHaveBeenCalledWith(
      "common.ai.image.tooLargeTitle",
      "common.ai.image.tooLargeMessage",
      "warning"
    );
  });
});
