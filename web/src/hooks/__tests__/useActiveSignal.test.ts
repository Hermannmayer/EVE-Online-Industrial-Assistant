import { describe, expect, it } from "vitest";
import { renderHook } from "@testing-library/react";
import { useActiveSignal } from "../useActiveSignal";

describe("useActiveSignal", () => {
  it("passes signal updates through while active", () => {
    const { result, rerender } = renderHook(
      ({ signal, active }) => useActiveSignal(signal, active),
      { initialProps: { signal: 1, active: true } }
    );
    expect(result.current).toBe(1);
    rerender({ signal: 3, active: true });
    expect(result.current).toBe(3);
  });

  it("freezes updates while inactive and flushes the latest value when reactivated", () => {
    const { result, rerender } = renderHook(
      ({ signal, active }) => useActiveSignal(signal, active),
      { initialProps: { signal: 2, active: true } }
    );
    expect(result.current).toBe(2);

    rerender({ signal: 2, active: false });
    rerender({ signal: 5, active: false });
    rerender({ signal: 8, active: false });
    expect(result.current).toBe(2);

    rerender({ signal: 8, active: true });
    expect(result.current).toBe(8);
  });

  it("keeps the same value when nothing changed during inactivity", () => {
    const { result, rerender } = renderHook(
      ({ signal, active }) => useActiveSignal(signal, active),
      { initialProps: { signal: 4, active: true } }
    );
    rerender({ signal: 4, active: false });
    expect(result.current).toBe(4);
    rerender({ signal: 4, active: true });
    expect(result.current).toBe(4);
  });
});
