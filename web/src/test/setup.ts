/**
 * Vitest 全局测试环境初始化：DOM polyfills、ECharts 与 i18next 默认 mock。
 */

import "@testing-library/jest-dom/vitest";
import { afterEach, vi } from "vitest";
import { cleanup } from "@testing-library/react";
import { appQueryClient } from "../lib/queryClient";

Object.defineProperty(window.navigator, "language", { value: "zh-CN", configurable: true });
Object.defineProperty(window.navigator, "languages", { value: ["zh-CN"], configurable: true });

afterEach(() => {
  cleanup();
  appQueryClient.clear();
  try {
    window.localStorage.clear();
    window.sessionStorage.clear();
  } catch {
    // 忽略存储不可用
  }
  delete (window as unknown as Record<string, unknown>).electronDesktop;
});

if (!window.matchMedia) {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

if (typeof globalThis.ResizeObserver === "undefined") {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
}

if (typeof globalThis.IntersectionObserver === "undefined") {
  globalThis.IntersectionObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
    takeRecords() {
      return [];
    }
  } as unknown as typeof IntersectionObserver;
}

if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = vi.fn();
}
if (!window.scrollTo) {
  window.scrollTo = vi.fn();
}

if (!navigator.clipboard) {
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: {
      writeText: vi.fn().mockResolvedValue(undefined),
      readText: vi.fn().mockResolvedValue(""),
    },
  });
}

if (typeof globalThis.BroadcastChannel === "undefined") {
  globalThis.BroadcastChannel = class {
    name: string;
    onmessage: ((ev: MessageEvent) => void) | null = null;
    constructor(name: string) {
      this.name = name;
    }
    postMessage() {}
    close() {}
    addEventListener() {}
    removeEventListener() {}
    dispatchEvent() {
      return false;
    }
  } as unknown as typeof BroadcastChannel;
}

if (typeof globalThis.EventSource === "undefined") {
  globalThis.EventSource = class {
    url: string;
    onopen: (() => void) | null = null;
    onmessage: ((ev: MessageEvent) => void) | null = null;
    onerror: ((ev: Event) => void) | null = null;
    readyState = 0;
    constructor(url: string) {
      this.url = url;
    }
    addEventListener() {}
    removeEventListener() {}
    close() {
      this.readyState = 2;
    }
  } as unknown as typeof EventSource;
}

const mockEchartsInstance = {
  setOption: vi.fn(),
  resize: vi.fn(),
  dispose: vi.fn(),
  on: vi.fn(),
  off: vi.fn(),
  convertFromPixel: vi.fn().mockReturnValue([0, 0]),
  convertToPixel: vi.fn().mockReturnValue([10, 10]),
};

vi.mock("echarts", () => ({
  init: vi.fn(() => mockEchartsInstance),
  __mockInstance: mockEchartsInstance,
}));

vi.mock("echarts/core", () => ({
  init: vi.fn(() => mockEchartsInstance),
  use: vi.fn(),
  __mockInstance: mockEchartsInstance,
}));

vi.mock("echarts/charts", () => ({
  BarChart: {},
  CandlestickChart: {},
  LineChart: {},
  PieChart: {},
  ScatterChart: {},
}));

vi.mock("echarts/components", () => ({
  AxisPointerComponent: {},
  BrushComponent: {},
  DataZoomComponent: {},
  GridComponent: {},
  LegendComponent: {},
  MarkAreaComponent: {},
  MarkLineComponent: {},
  MarkPointComponent: {},
  TitleComponent: {},
  ToolboxComponent: {},
  TooltipComponent: {},
}));

vi.mock("echarts/renderers", () => ({
  CanvasRenderer: {},
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (!opts) return key;
      let s = key;
      for (const [k, v] of Object.entries(opts)) {
        s = s.replace(new RegExp(`\\{\\{${k}\\}\\}`, "g"), String(v));
      }
      return s;
    },
    i18n: {
      language: "zh-CN",
      resolvedLanguage: "zh-CN",
      changeLanguage: vi.fn(),
      t: (key: string) => key,
    },
  }),
  initReactI18next: {
    type: "3rdParty",
    init: () => {},
  },
  Trans: ({ children }: { children: unknown }) => children,
}));
