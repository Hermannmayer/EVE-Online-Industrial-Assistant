import { describe, it, expect } from "vitest";
import { stripMultibuyAsterisk } from "../components/lpStore/lpFormat";
import { formatMultibuyClean } from "../components/pulse/pulseFormat";

describe("monitor formatting helpers: multibuy asterisk strip", () => {
  it("strips EVE multibuy trailing asterisk", () => {
    expect(stripMultibuyAsterisk("Tritanium*")).toBe("Tritanium");
    expect(stripMultibuyAsterisk("Pyerite* 100")).toBe("Pyerite 100");
    expect(formatMultibuyClean("Drake*", 2)).toBe("Drake 2");
  });
});
