/**
 * useAiChatState 状态机与 helpers 归一化回归测试。
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { useAiChatState } from "../useAiChatState";
import { normalizeMsg, normalizeNav, routeForTool } from "../helpers";

describe("ai chat helpers", () => {
  it("normalizeNav 与 routeForTool 映射别名与前缀", () => {
    expect(normalizeNav("monitor")).toBe("watchlist");
    expect(normalizeNav("market")).toBe("trade");
    expect(normalizeNav("contracts")).toBe("contract");
    expect(normalizeNav("unknown")).toBe("watchlist");
    expect(routeForTool("nonexistent_tool")).toBeNull();
  });

  it("normalizeMsg 解析 JSON 字符串 tool_steps 并过滤无效 evidence", () => {
    const msg = normalizeMsg({
      role: "assistant",
      text: "done",
      tool_steps: JSON.stringify([{ tool: "market.query", status: "error", duration_ms: 42 }]),
      evidence: [{ label: "行情", nav: "market" }, { label: "" }],
    });
    expect(msg.content).toBe("done");
    expect(msg.toolSteps).toEqual([
      { name: "market.query", status: "error", summary: undefined, duration_ms: 42 },
    ]);
    expect(msg.evidence).toEqual([{ label: "行情", nav: "trade", tool: undefined }]);
  });
});

describe("useAiChatState", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("P0-08: migrateSessionKey 将草稿会话键与 abort 句柄迁移到新会话 ID", () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      return new Response(JSON.stringify({ items: [], configured: false, model: "" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() => useAiChatState({ aiOpen: true, settingsChangedVer: 0 }));
    const ctrl = new AbortController();

    act(() => {
      result.current.setSessionMessages("", [{ role: "user", content: "hello" }]);
      result.current.setSessionRunning("", true);
      result.current.abortMapRef.current[""] = ctrl;
      result.current.reqIdMapRef.current[""] = "req-1";
    });

    act(() => {
      result.current.migrateSessionKey("", "s-1");
    });

    expect(result.current.messagesBySession[""]).toBeUndefined();
    expect(result.current.messagesBySession["s-1"]).toEqual([{ role: "user", content: "hello" }]);
    expect(result.current.runningBySession["s-1"]).toBe(true);
    expect(result.current.abortMapRef.current["s-1"]).toBe(ctrl);
    expect(result.current.reqIdMapRef.current["s-1"]).toBe("req-1");
  });

  it("执行模式持久化且卸载时自动 abort 所有进行中请求；流式期间不被 settingsChangedVer 覆盖", async () => {
    let sessionsCallCount = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/ai/sessions") && !url.includes("/messages")) {
        sessionsCallCount += 1;
        return new Response(
          JSON.stringify({ items: [{ id: "s-1", title: "S1", active: true }], active_session_id: "s-1" }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ configured: true, model: "gpt-test", messages: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result, rerender, unmount } = renderHook(
      ({ ver }) => useAiChatState({ aiOpen: false, settingsChangedVer: ver }),
      { initialProps: { ver: 0 } }
    );

    await waitFor(() => {
      expect(sessionsCallCount).toBe(1);
    });

    act(() => {
      result.current.setExecutionMode("auto");
    });
    expect(window.localStorage.getItem("eve_ai_execution_mode")).toBe("auto");

    const ctrl = new AbortController();
    const abortSpy = vi.spyOn(ctrl, "abort");
    act(() => {
      result.current.setSessionRunning("s-1", true);
      result.current.abortMapRef.current["s-1"] = ctrl;
    });

    rerender({ ver: 1 });
    await waitFor(() => {
      expect(sessionsCallCount).toBe(1);
    });

    unmount();
    expect(abortSpy).toHaveBeenCalledTimes(1);
  });
});
