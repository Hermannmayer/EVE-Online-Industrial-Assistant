import { describe, it, expect } from "vitest";
import { fmtCompactIsk, isValued } from "../types";

describe("contract types helpers: valuation and compact ISK formatting", () => {
  it("evaluates isValued strictly against UNVALUED_STATUSES", () => {
    expect(isValued({ status: "ok" })).toBe(true);
    expect(isValued({ status: "no_price" })).toBe(false);
    expect(isValued({ status: "no_items" })).toBe(false);
  });

  it("formats compact ISK across B / M / K / null boundaries", () => {
    expect(fmtCompactIsk(2_500_000_000)).toContain("B");
    expect(fmtCompactIsk(1_500_000)).toContain("M");
    expect(fmtCompactIsk(null)).toBe("—");
  });
});
