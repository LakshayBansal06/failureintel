import { describe, expect, it } from "vitest";
import { fmtDate, fmtNum, fmtPct, OUTCOME_LABEL, OUTCOME_STYLE } from "./format";
import { toCsv } from "./csv";

describe("format", () => {
  it("formats numbers, percentages and UTC dates", () => {
    expect(fmtNum(1.23456, 2)).toBe("1.23");
    expect(fmtNum(null)).toBe("—");
    expect(fmtPct(0.256, 1)).toBe("25.6%");
    expect(fmtDate("2025-03-08T09:00:00")).toBe("2025-03-08");
  });
  it("gives every outcome a label and a non-colour glyph", () => {
    for (const k of Object.keys(OUTCOME_LABEL)) {
      expect(OUTCOME_STYLE[k].glyph.length).toBeGreaterThan(0);
    }
    expect(new Set(Object.values(OUTCOME_STYLE).map((s) => s.glyph)).size).toBe(Object.keys(OUTCOME_STYLE).length);
  });
  it("escapes CSV", () => {
    expect(
      toCsv(
        [{ a: 'x,"y"', b: 2 }],
        [
          { key: "a", header: "A" },
          { key: "b", header: "B" },
        ],
      ),
    ).toBe('A,B\n"x,""y""",2');
  });
});
