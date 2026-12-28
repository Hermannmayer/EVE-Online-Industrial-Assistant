import { describe, it, expect } from "vitest";
import { compareSortValues, toCsvText } from "../helpers";

describe("viewer helpers: sorting and RFC 4180 CSV escaping", () => {
  it("always puts null and NaN at bottom regardless of sort direction", () => {
    expect(compareSortValues(null, 5, "asc")).toBeGreaterThan(0);
    expect(compareSortValues(null, 5, "desc")).toBeGreaterThan(0);
    expect(compareSortValues(Number.NaN, 1, "asc")).toBeGreaterThan(0);
    expect(compareSortValues(Number.NaN, 1, "desc")).toBeGreaterThan(0);
    expect(compareSortValues(1, 2, "asc")).toBeLessThan(0);
    expect(compareSortValues(1, 2, "desc")).toBeGreaterThan(0);
  });

  it("escapes quotes, commas and newlines in CSV output", () => {
    const csv = toCsvText(
      ["Name", "Note"],
      [
        ['Item "A"', "a,b"],
        ["Line\nBreak", 42],
        [null, undefined],
      ]
    );
    expect(csv).toContain('"Item ""A"""');
    expect(csv).toContain('"a,b"');
    expect(csv).toContain('"Line\nBreak"');
    expect(csv).toContain("42");
  });
});
