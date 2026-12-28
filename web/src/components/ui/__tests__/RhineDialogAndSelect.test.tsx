import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, act } from "@testing-library/react";
import { RhineSearchField } from "../RhineControls";

describe("RhineSearchField debounce behavior", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("does not fire onSubmit on initial mount and submits immediately on Enter", () => {
    const onChange = vi.fn();
    const onSubmit = vi.fn();
    render(<RhineSearchField value="trit" onChange={onChange} onSubmit={onSubmit} placeholder="search" />);

    act(() => {
      vi.advanceTimersByTime(500);
    });
    expect(onSubmit).not.toHaveBeenCalled();

    const input = screen.getByPlaceholderText("search");
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });
});
