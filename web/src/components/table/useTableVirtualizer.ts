/**
 * 共享表格虚拟滚动 Hook：基于 `@tanstack/react-virtual` 提供行索引切片与上下 spacer 高度，
 * 并在 jsdom 或首帧未测得容器高度时安全回退渲染前 N 行。
 */

import { useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";

export interface UseTableVirtualizerOptions {
  /** 预估单行高度（像素），默认 32。 */
  estimateSize?: number;
  /** 视口上下预渲染行数，默认 8。 */
  overscan?: number;
  /** 容器高度为 0（如 jsdom/首帧）时的最大回退渲染行数，默认 50。 */
  fallbackLimit?: number;
}

export interface UseTableVirtualizerResult {
  /** 绑定到表格外层 `overflow-auto` 滚动容器的 ref。 */
  scrollRef: React.RefObject<HTMLDivElement | null>;
  /** 当前需要渲染的数据行索引列表。 */
  indices: number[];
  /** 顶部占位 spacer 行高度（px）。 */
  topPad: number;
  /** 底部占位 spacer 行高度（px）。 */
  bottomPad: number;
}

/**
 * 为原生 `<table>` 提供轻量级行虚拟化能力，兼容无布局环境的单测渲染。
 */
export function useTableVirtualizer(
  count: number,
  options: UseTableVirtualizerOptions = {}
): UseTableVirtualizerResult {
  const { estimateSize = 32, overscan = 8, fallbackLimit = 50 } = options;
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const virtualizer = useVirtualizer({
    count,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => estimateSize,
    overscan,
  });

  const virtualItems = virtualizer.getVirtualItems();
  const useFallback = count > 0 && virtualItems.length === 0;

  if (useFallback) {
    const limit = Math.max(0, Math.min(count, fallbackLimit));
    return {
      scrollRef,
      indices: Array.from({ length: limit }, (_, i) => i),
      topPad: 0,
      bottomPad: 0,
    };
  }

  const topPad = virtualItems.length > 0 ? virtualItems[0].start : 0;
  const lastEnd = virtualItems.length > 0 ? virtualItems[virtualItems.length - 1].end : 0;
  const bottomPad = Math.max(0, virtualizer.getTotalSize() - lastEnd);

  return {
    scrollRef,
    indices: virtualItems.map((item) => item.index),
    topPad,
    bottomPad,
  };
}
