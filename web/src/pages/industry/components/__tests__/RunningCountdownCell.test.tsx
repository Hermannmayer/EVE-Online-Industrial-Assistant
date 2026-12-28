import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, act } from "@testing-library/react";
import { RunningCountdownCell } from "../RunningCountdownCell";

describe("RunningCountdownCell (Batch 2.3 timestamp-based countdown)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("uses end timestamp delta instead of decrementing ticks and respects document.hidden", () => {
    const start = new Date("2026-01-01T00:00:00Z").getTime();
    vi.setSystemTime(start);

    render(<RunningCountdownCell initialSec={10} />);
    expect(screen.getByText(/industry\.countdown\.remaining/)).toBeInTheDocument();

    Object.defineProperty(document, "hidden", { configurable: true, value: true });
    act(() => {
      vi.setSystemTime(start + 15_000);
      vi.advanceTimersByTime(1000);
    });
    expect(screen.queryByText(/industry\.countdown\.overdue/)).not.toBeInTheDocument();

    Object.defineProperty(document, "hidden", { configurable: true, value: false });
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(screen.getByText("industry.countdown.overdue")).toBeInTheDocument();
  });
});
