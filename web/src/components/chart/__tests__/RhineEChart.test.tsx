import { describe, it, expect, vi, beforeEach } from "vitest";
import { render } from "@testing-library/react";
import * as echarts from "echarts/core";
import { RhineEChart } from "../RhineEChart";

describe("RhineEChart (Batch 2.1 perf regression)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("uses { notMerge: false, lazyUpdate: true } on regular updates and disposes on unmount", () => {
    const mockInst = (echarts as unknown as { __mockInstance: { setOption: ReturnType<typeof vi.fn>; dispose: ReturnType<typeof vi.fn> } }).__mockInstance;
    const { rerender, unmount } = render(
      <RhineEChart option={{ xAxis: { data: ["a", "b"] }, series: [{ type: "line", data: [1, 2] }] }} />
    );
    expect(mockInst.setOption).toHaveBeenLastCalledWith(
      expect.any(Object),
      { notMerge: false, lazyUpdate: true }
    );

    rerender(
      <RhineEChart option={{ xAxis: { data: ["a", "b"] }, series: [{ type: "line", data: [2, 3] }] }} />
    );
    expect(mockInst.setOption).toHaveBeenLastCalledWith(
      expect.any(Object),
      { notMerge: false, lazyUpdate: true }
    );

    unmount();
    expect(mockInst.dispose).toHaveBeenCalledTimes(1);
  });
});
