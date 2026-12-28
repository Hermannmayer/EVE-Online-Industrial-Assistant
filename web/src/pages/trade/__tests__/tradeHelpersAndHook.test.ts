import { describe, it, expect } from "vitest";
import { formatAgeText, formatOrderChange } from "../helpers";

describe("trade helpers: order change and UTC age formatting", () => {
  it("formats order change safely across null/positive/negative", () => {
    expect(formatOrderChange(null)).toBeTruthy();
    expect(formatOrderChange(undefined)).toBeTruthy();
    expect(formatOrderChange(12.4)).toContain("12");
    expect(formatOrderChange(-5.1)).toContain("5");
  });

  it("handles empty and timestamp strings in formatAgeText", () => {
    expect(formatAgeText(null)).toBeTruthy();
    expect(formatAgeText("")).toBeTruthy();
    expect(formatAgeText("2020-01-01 00:00:00")).toBeTruthy();
    expect(formatAgeText("2020-01-01T00:00:00Z")).toBeTruthy();
  });
});
