import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { compareSortValues, fmtDurationSec, fmtPct, fmtPrice, parseIntParam, toCsvText } from "../helpers";

const apiGetMock = vi.fn();

vi.mock("../../../../lib/api", () => ({
  apiGet: (...args: unknown[]) => apiGetMock(...args),
}));

import { PlanQuickSwitcher } from "../PlanQuickSwitcher";

describe("viewer helpers: sorting, formatting and RFC 4180 CSV escaping", () => {
  it("always puts null, undefined and NaN at bottom regardless of sort direction", () => {
    expect(compareSortValues(null, 5, "asc")).toBeGreaterThan(0);
    expect(compareSortValues(null, 5, "desc")).toBeGreaterThan(0);
    expect(compareSortValues(undefined, 5, "asc")).toBeGreaterThan(0);
    expect(compareSortValues(undefined, null, "asc")).toBe(0);
    expect(compareSortValues(Number.NaN, 1, "asc")).toBeGreaterThan(0);
    expect(compareSortValues(Number.NaN, 1, "desc")).toBeGreaterThan(0);
    expect(compareSortValues(1, 2, "asc")).toBeLessThan(0);
    expect(compareSortValues(1, 2, "desc")).toBeGreaterThan(0);
  });

  it("escapes quotes, commas, newlines and emits empty cells for [null, undefined]", () => {
    const csv = toCsvText(
      ["Name", "Note"],
      [
        ['Item "A"', "a,b"],
        ["Line\nBreak", 42],
        [null, undefined],
      ]
    );
    const lines = csv.split("\n");
    expect(csv).toContain('"Item ""A"""');
    expect(csv).toContain('"a,b"');
    expect(csv).toContain('"Line\nBreak"');
    expect(csv).toContain("42");
    expect(lines[lines.length - 1]).toBe(",");
  });

  it("handles duration, price, percentage and integer param boundaries", () => {
    expect(fmtDurationSec(0)).toBe("0s");
    expect(fmtDurationSec(-5)).toBe("0s");
    expect(fmtPrice(null)).toBe("—");
    expect(fmtPrice(0.0045)).toBe("0.0045");
    expect(fmtPct(null)).toBe("—");
    expect(fmtPct(12.345)).toBe("12.35%");
    expect(parseIntParam("42.9")).toBe(42);
    expect(parseIntParam("abc", 7)).toBe(7);
  });
});

describe("PlanQuickSwitcher viewer shell", () => {
  beforeEach(() => {
    apiGetMock.mockReset();
  });

  it("filters out synthetic plans, renders selector when >1 valid plans, and calls onSelect", async () => {
    const onSelect = vi.fn();
    apiGetMock.mockResolvedValue({
      items: [
        { id: 0, product_name: "Synthetic", _synthetic: true },
        { id: 10, product_type_id: 603, product_name: "Merlin" },
        { id: 20, product_type_id: 604, product_name: "Kestrel" },
      ],
    });

    render(<PlanQuickSwitcher value="10" mode="product" onSelect={onSelect} />);
    const select = await screen.findByRole("combobox");
    expect(select).toHaveTextContent("#10 Merlin");

    fireEvent.click(select);
    expect(screen.queryByRole("option", { name: /Synthetic/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("option", { name: "#20 Kestrel" }));
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ id: 20, product_name: "Kestrel" }));
  });

  it("stays hidden when API returns <=1 eligible plan or fails", async () => {
    apiGetMock.mockRejectedValue(new Error("offline"));
    const { container } = render(<PlanQuickSwitcher value="" mode="plan" onSelect={vi.fn()} />);
    await waitFor(() => {
      expect(apiGetMock).toHaveBeenCalledWith("/api/industry/plans");
    });
    expect(container.firstChild).toBeNull();
  });
});
