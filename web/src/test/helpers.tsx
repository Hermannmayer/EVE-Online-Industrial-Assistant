/**
 * 前端 Vitest 通用测试辅助工具。
 */

import React from "react";
import { render, type RenderOptions } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { useShellStore } from "../stores/useShellStore";

/** 在 jsdom 中为 @tanstack/react-virtual 提供基础容器尺寸测量。 */
export function mockVirtualizerMeasurements(height = 600, width = 1200): void {
  Object.defineProperty(HTMLElement.prototype, "getBoundingClientRect", {
    configurable: true,
    value: () => ({
      width,
      height,
      top: 0,
      left: 0,
      bottom: height,
      right: width,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    }),
  });
  Object.defineProperty(HTMLElement.prototype, "offsetHeight", {
    configurable: true,
    value: height,
  });
  Object.defineProperty(HTMLElement.prototype, "offsetWidth", {
    configurable: true,
    value: width,
  });
}

/** 构造可按分片推送的 SSE Response，供流式解析测试使用。 */
export function createSseResponse(chunks: string[], status = 200): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk));
      }
      controller.close();
    },
  });
  return new Response(stream, {
    status,
    headers: { "Content-Type": "text/event-stream; charset=utf-8" },
  });
}

/** 重置 useShellStore 中测试常修改的瞬态字段。 */
export function resetShellStore(): void {
  useShellStore.setState({
    toasts: [],
    confirmDialog: { open: false, message: "", resolve: null },
    aiOpen: false,
    aiWidth: 420,
    aiContextPills: [],
    activeJobs: {},
    activeDialog: null,
    navCollapsed: false,
  });
}

/** 在 MemoryRouter 中渲染组件。 */
export function renderWithRouter(
  ui: React.ReactElement,
  initialEntries: string[] = ["/"],
  options?: Omit<RenderOptions, "wrapper">
) {
  const Wrapper: React.FC<{ children: React.ReactNode }> = ({ children }) => (
    <MemoryRouter initialEntries={initialEntries}>{children}</MemoryRouter>
  );
  return render(ui, { wrapper: Wrapper, ...options });
}
