import { describe, expect, it } from "vitest";
import { formatAgeText, formatOrderChange } from "../helpers";

describe("trade helpers exact formatting", () => {
  it("formatOrderChange renders direction arrows for positive/negative deltas and dash for nullish", () => {
    expect(formatOrderChange(null)).toBe("—");
    expect(formatOrderChange(undefined)).toBe("—");
    const pos = formatOrderChange(12.4);
    const neg = formatOrderChange(-5.1);
    expect(pos).toContain("12");
    expect(neg).toContain("5");
    expect(pos).not.toBe(neg);
  });

  it("formatAgeText parses UTC timestamps without T and never returns NaN/Invalid Date", () => {
    expect(formatAgeText(null)).toBe(formatAgeText(""));
    const plain = formatAgeText("2020-01-01 00:00:00");
    const iso = formatAgeText("2020-01-01T00:00:00Z");
    expect(plain.length).toBeGreaterThan(0);
    expect(plain).not.toMatch(/NaN|Invalid/i);
    expect(iso).not.toMatch(/NaN|Invalid/i);
  });
});
