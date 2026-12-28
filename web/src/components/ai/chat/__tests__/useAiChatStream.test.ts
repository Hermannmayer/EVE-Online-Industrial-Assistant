/**
 * useAiChatStream 流式 SSE 解析、错误保留部分内容、后台未读完成与取消请求回归测试。
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useAiChatState } from "../useAiChatState";
import { useAiChatStream } from "../useAiChatStream";
import { createSseResponse } from "../../../../test/helpers";

describe("useAiChatStream", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("跨 chunk 解析 SSE、尾部缺 \\n\\n 仍会 flush，且 error 事件保留已输出文本", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/ai/chat/stream")) {
        return createSseResponse([
          'data: {"type":"session","session_id":"s-1"}\n\n',
          'data: {"type":"delta","content":"你好',
          '"}\n\n',
          'data: {"type":"error","message":"rate limited","code":"429"}',
        ]);
      }
      return new Response(JSON.stringify({ items: [], configured: true, model: "m" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const pushToast = vi.fn();
    const setNav = vi.fn();

    const { result } = renderHook(() => {
      const state = useAiChatState({ aiOpen: true, settingsChangedVer: 0 });
      const stream = useAiChatStream({
        state,
        activeNav: "query",
        contextPills: [],
        pendingPrompt: null,
        consumePendingAiPrompt: () => null,
        setNav,
        pushToast,
      });
      return { state, stream };
    });

    await act(async () => {
      await result.current.stream.sendPrompt("测试流式");
    });

    expect(result.current.state.activeSessionId).toBe("s-1");
    const msgs = result.current.state.messagesBySession["s-1"];
    expect(msgs).toHaveLength(2);
    expect(msgs[1].content).toBe("你好");
    expect(msgs[1].failed).toBe(true);
    expect(msgs[1].errorInfo?.code).toBe("429");
  });

  it("后台会话完成后标记 unreadDoneSessions", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/ai/chat/stream")) {
        return createSseResponse([
          'data: {"type":"delta","content":"后台回复"}\n\n',
          'data: {"type":"done","meta":"fast"}\n\n',
        ]);
      }
      return new Response(JSON.stringify({ items: [], configured: true, model: "m" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() => {
      const state = useAiChatState({ aiOpen: true, settingsChangedVer: 0 });
      const stream = useAiChatStream({
        state,
        activeNav: "query",
        contextPills: [],
        pendingPrompt: null,
        consumePendingAiPrompt: () => null,
        setNav: vi.fn(),
        pushToast: vi.fn(),
      });
      return { state, stream };
    });

    act(() => {
      result.current.state.setActiveSessionId("s-bg");
    });

    const streamPromise = act(async () => {
      const p = result.current.stream.sendPrompt("bg");
      result.current.state.setActiveSessionId("s-other");
      await p;
    });
    await streamPromise;

    expect(result.current.state.unreadDoneSessions["s-bg"]).toBe(true);
  });

  it("stopStream 中止控制器并调用 /api/ai/chat/cancel", async () => {
    const cancelCalls: Array<{ url: string; body: string }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/ai/chat/cancel")) {
        cancelCalls.push({ url, body: String(init?.body || "") });
      }
      return new Response(JSON.stringify({ items: [], configured: true, model: "m" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() => {
      const state = useAiChatState({ aiOpen: true, settingsChangedVer: 0 });
      const stream = useAiChatStream({
        state,
        activeNav: "query",
        contextPills: [],
        pendingPrompt: null,
        consumePendingAiPrompt: () => null,
        setNav: vi.fn(),
        pushToast: vi.fn(),
      });
      return { state, stream };
    });

    const ctrl = new AbortController();
    const abortSpy = vi.spyOn(ctrl, "abort");
    act(() => {
      result.current.state.setActiveSessionId("s-1");
      result.current.state.setSessionRunning("s-1", true);
      result.current.state.abortMapRef.current["s-1"] = ctrl;
      result.current.state.reqIdMapRef.current["s-1"] = "req-cancel-1";
    });

    act(() => {
      result.current.stream.stopStream("s-1");
    });

    expect(abortSpy).toHaveBeenCalledTimes(1);
    expect(result.current.state.runningBySession["s-1"]).toBeUndefined();
    expect(cancelCalls).toHaveLength(1);
    expect(JSON.parse(cancelCalls[0].body)).toEqual({ request_id: "req-cancel-1" });
  });
});
