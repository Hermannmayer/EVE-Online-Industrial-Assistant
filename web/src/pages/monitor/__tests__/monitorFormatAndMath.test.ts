import { describe, it, expect } from "vitest";
import { stripMultibuyAsterisk } from "../components/lpStore/lpFormat";
import { cleanItemName, rowTid } from "../components/legacyMer/legacyMerFormat";
import { formatMultibuyClean } from "../components/pulse/pulseFormat";

describe("monitor formatting helpers: multibuy asterisk strip & rowTid normalization", () => {
  it("strips EVE multibuy trailing asterisk", () => {
    expect(stripMultibuyAsterisk("Tritanium*")).toBe("Tritanium");
    expect(stripMultibuyAsterisk("Pyerite* 100")).toBe("Pyerite 100");
    expect(formatMultibuyClean("Drake*", 2)).toBe("Drake 2");
  });

  it("normalizes cleanItemName and rowTid across camelCase/snake_case", () => {
    expect(cleanItemName("Tritanium*")).toBe("Tritanium");
    expect(rowTid({ typeId: 34 })).toBe(34);
    expect(rowTid({ type_id: 35 })).toBe(35);
    expect(rowTid({})).toBe(0);
  });
});
