import { describe, it, expect } from "vitest";
import type { TFunction } from "i18next";
import {
  contentCellText,
  fmtCompactIsk,
  fmtCompactIskUnsigned,
  fmtPctSigned,
  fmtRemaining,
  isValued,
} from "../types";
import { buildMainColumns } from "../components/mainColumns";

const fakeT = ((key: string, opts?: Record<string, unknown>) => {
  if (!opts) return key;
  return `${key}:${JSON.stringify(opts)}`;
}) as unknown as TFunction;

describe("contract types helpers: valuation and compact ISK formatting", () => {
  it("evaluates isValued strictly against UNVALUED_STATUSES", () => {
    expect(isValued({ status: "ok" })).toBe(true);
    expect(isValued({ status: "no_price" })).toBe(false);
    expect(isValued({ status: "no_items" })).toBe(false);
  });

  it("formats compact ISK across B / M / K / sub-K / negative / null boundaries", () => {
    expect(fmtCompactIsk(2_500_000_000)).toBe("+2.50B");
    expect(fmtCompactIsk(-1_250_000_000)).toBe("-1.25B");
    expect(fmtCompactIsk(1_500_000)).toBe("+1.5M");
    expect(fmtCompactIsk(12_345)).toBe("+12K");
    expect(fmtCompactIsk(420)).toBe("+420");
    expect(fmtCompactIsk(null)).toBe("—");
    expect(fmtCompactIsk("")).toBe("—");
    expect(fmtCompactIsk("abc")).toBe("—");

    expect(fmtCompactIskUnsigned(1_000_000_000)).toBe("1.00B");
    expect(fmtCompactIskUnsigned(-1_000_000)).toBe("-1.0M");
    expect(fmtCompactIskUnsigned(1_000)).toBe("1K");
    expect(fmtCompactIskUnsigned(undefined)).toBe("—");
  });

  it("formats signed percentages, remaining time, and content cell summary", () => {
    expect(fmtPctSigned(12.34)).toBe("+12.3%");
    expect(fmtPctSigned(-3.45)).toBe("-3.5%");
    expect(fmtPctSigned(null)).toBe("—");
    expect(fmtRemaining(0, fakeT)).toBe("contract.remaining.expired");
    expect(fmtRemaining(90_000, fakeT)).toContain("contract.remaining.daysHours");
    expect(fmtRemaining(3_700, fakeT)).toContain("contract.remaining.hoursMinutes");
    expect(contentCellText({ top_item_name: "Tritanium", item_count: 1 })).toBe("Tritanium");
    expect(contentCellText({ top_item_name: "Tritanium", item_count: 4 })).toBe("Tritanium +3");
  });
});

describe("contract mainColumns definitions", () => {
  it("builds non-empty column sets for both item_exchange and auction tabs with expected accessors", () => {
    const cols = buildMainColumns(fakeT);
    expect(cols.item_exchange.length).toBeGreaterThanOrEqual(6);
    expect(cols.auction.length).toBeGreaterThanOrEqual(6);

    const exchangeIds = cols.item_exchange.map((c) => c.id).filter(Boolean);
    const auctionIds = cols.auction.map((c) => c.id).filter(Boolean);
    expect(exchangeIds.length).toBeGreaterThan(0);
    expect(auctionIds.length).toBeGreaterThan(0);
    expect(new Set(exchangeIds).size).toBe(exchangeIds.length);
    expect(new Set(auctionIds).size).toBe(auctionIds.length);
  });
});
