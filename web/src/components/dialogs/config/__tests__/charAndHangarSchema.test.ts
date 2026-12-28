import { describe, it, expect } from "vitest";
import { normalizeSchema } from "../charSchema";
import { parseEsiBinding } from "../hangarSchema";

describe("charSchema & hangarSchema normalization", () => {
  it("normalizes partial character schema with safe fallbacks", () => {
    const schema = normalizeSchema({});
    expect(schema.categories).toEqual([]);
    expect(schema.implants).toEqual([]);
    expect(schema.trade_hubs.length).toBeGreaterThan(0);
    expect(schema.slot_titles.length).toBe(3);
  });

  it("parses valid and malformed esi_binding JSON safely", () => {
    expect(parseEsiBinding(null)).toEqual({ mode: "manual" });
    expect(parseEsiBinding("{bad-json")).toEqual({ mode: "manual" });
    expect(parseEsiBinding(JSON.stringify({ mode: "unknown" }))).toEqual({ mode: "manual" });

    expect(
      parseEsiBinding(
        JSON.stringify({
          mode: "corp",
          char_id: "12345",
          char_name: "  Boss  ",
          location_id: 60003760,
          division: "CorpSAG2",
        })
      )
    ).toEqual({
      mode: "corp",
      char_id: 12345,
      char_name: "Boss",
      location_id: 60003760,
      location_name: undefined,
      division: "CorpSAG2",
      division_label: undefined,
    });
  });
});
