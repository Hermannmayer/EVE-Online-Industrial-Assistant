/**
 * App 根装配回归测试：子窗口路由壳层、主工作区 keep-alive、SSE 降级轮询与跨窗 AI 桥接。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import { useShellStore } from "../stores/useShellStore";
import { resetShellStore } from "../test/helpers";

vi.mock("../components/shell/SplashScreen", () => ({
  SplashScreen: () => <div data-testid="mock-splash">SPLASH</div>,
}));
vi.mock("../components/ai/AiChatOverlay", () => ({
  AiChatOverlay: () => <div data-testid="mock-ai-overlay">AI</div>,
}));
vi.mock("../components/shell/AppShell", () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="mock-app-shell">{children}</div>
  ),
}));
vi.mock("../components/shell/ChildWindowTitleBar", () => ({
  ChildWindowTitleBar: ({ title }: { title?: string }) => (
    <header data-testid="child-title-bar">{title}</header>
  ),
}));
vi.mock("../pages/query/QueryPage", () => ({
  QueryPage: () => <div data-testid="page-query">QUERY_PAGE</div>,
  AllItemsBrowser: () => <div data-testid="page-all-items">ALL_ITEMS</div>,
}));
vi.mock("../pages/industry/IndustryPage", () => ({
  IndustryPage: () => <div data-testid="page-industry">INDUSTRY_PAGE</div>,
}));
vi.mock("../pages/windows/LauncherAndProcurement", () => ({
  LauncherWindow: () => <div data-testid="win-launcher">LAUNCHER_WIN</div>,
  ProcurementWindow: () => <div data-testid="win-procurement">PROCUREMENT_WIN</div>,
}));

import App from "../App";

interface MockEsInstance {
  url: string;
  onopen: (() => void) | null;
  onmessage: ((ev: MessageEvent) => void) | null;
  onerror: ((ev: Event) => void) | null;
  close: ReturnType<typeof vi.fn>;
}

describe("App", () => {
  let esInstances: MockEsInstance[] = [];
  let originalEs: typeof EventSource;

  beforeEach(() => {
    resetShellStore();
    useShellStore.setState({
      activeNav: "query",
      hydrated: false,
      initialized: true,
    } as never);
    esInstances = [];
    originalEs = globalThis.EventSource;
    globalThis.EventSource = class {
      url: string;
      onopen: (() => void) | null = null;
      onmessage: ((ev: MessageEvent) => void) | null = null;
      onerror: ((ev: Event) => void) | null = null;
      close = vi.fn();
      constructor(url: string) {
        this.url = url;
        esInstances.push(this as unknown as MockEsInstance);
      }
    } as unknown as typeof EventSource;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/system/jobs")) {
        return new Response(
          JSON.stringify({
            jobs: [{ id: "j-1", kind: "data_sync", title: "同步市场", status: "running", progress: 50 }],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    globalThis.EventSource = originalEs;
    window.history.pushState({}, "", "/");
  });

  it("/window/launcher 路由使用 ChildWindowFrame 包装且不播放 SplashScreen", async () => {
    window.history.pushState({}, "", "/window/launcher");
    render(<App />);

    expect(await screen.findByTestId("child-title-bar")).toHaveTextContent("产线启动器");
    expect(await screen.findByTestId("win-launcher")).toBeInTheDocument();
    expect(screen.queryByTestId("mock-splash")).not.toBeInTheDocument();
    expect(screen.queryByTestId("mock-app-shell")).not.toBeInTheDocument();
  });

  it("主工作区切换导航时保留已挂载页面（keep-alive）", async () => {
    window.history.pushState({}, "", "/");
    render(<App />);

    const queryEl = await screen.findByTestId("page-query");
    expect(queryEl).toBeVisible();
    expect(queryEl.parentElement).not.toHaveAttribute("aria-hidden", "true");

    act(() => {
      useShellStore.getState().setNav("industry");
    });

    const industryEl = await screen.findByTestId("page-industry");
    expect(industryEl).toBeVisible();
    expect(industryEl.parentElement).not.toHaveAttribute("aria-hidden", "true");
    expect(queryEl.parentElement?.hidden).toBe(false);
    expect(queryEl.parentElement).toHaveClass("hidden");
    expect(queryEl).toBeInTheDocument();
  });

  it("EventSource 建连后接收消息更新状态，出错时降级为 5s 轮询任务列表", async () => {
    vi.useFakeTimers();
    window.history.pushState({}, "", "/");
    const { unmount } = render(<App />);

    expect(esInstances.length).toBeGreaterThanOrEqual(1);
    const es = esInstances[0];
    expect(es.url).toContain("/api/events/stream");

    act(() => {
      es.onmessage?.(
        new MessageEvent("message", {
          data: JSON.stringify({
            event: "job_progress",
            data: { id: "job-9", kind: "data_sync", title: "同步蓝图", status: "running", progress: 30 },
          }),
        })
      );
    });
    expect(useShellStore.getState().activeJobs["job-9"]?.title).toBe("同步蓝图");

    act(() => {
      es.onerror?.(new Event("error"));
    });

    await act(async () => {
      vi.advanceTimersByTime(5100);
      await Promise.resolve();
    });

    expect(useShellStore.getState().activeJobs["j-1"]?.title).toBe("同步市场");

    unmount();
    expect(es.close).toHaveBeenCalled();
  });

  it("监听 storage 的 eve_ask_ai_bridge 会打开 AI 面板并派发自定义事件", async () => {
    window.history.pushState({}, "", "/");
    render(<App />);

    const received: string[] = [];
    const handler = (e: Event) => {
      received.push((e as CustomEvent<{ prompt: string }>).detail.prompt);
    };
    window.addEventListener("eve-ask-ai", handler);

    act(() => {
      window.dispatchEvent(
        new StorageEvent("storage", {
          key: "eve_ask_ai_bridge",
          newValue: JSON.stringify({ prompt: "  分析吉它物价  " }),
        })
      );
    });

    await waitFor(() => {
      expect(useShellStore.getState().aiOpen).toBe(true);
      expect(received).toEqual(["分析吉它物价"]);
    });

    window.removeEventListener("eve-ask-ai", handler);
  });
});
