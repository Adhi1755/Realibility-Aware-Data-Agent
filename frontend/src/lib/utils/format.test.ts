import { describe, expect, it } from "vitest";
import { fmtNumber, fmtP, fmtPercent, fmtSigned, humanize, levelLabel, superscript } from "./format";

describe("format", () => {
  it("formats p-values in scientific notation with superscripts", () => {
    expect(fmtP(6.2216e-24)).toBe("6.2 × 10⁻²⁴");
    expect(fmtP(0.0312)).toBe("0.031");
    expect(fmtP(0.4)).toBe("0.40");
    expect(fmtP(null)).toBe("—");
    expect(fmtP(0)).toBe("< 10⁻³⁰⁰");
  });
  it("formats signed effects", () => {
    expect(fmtSigned(2.186226)).toBe("+2.186");
    expect(fmtSigned(-0.5)).toBe("−0.5");
    expect(fmtSigned(Number.NaN)).toBe("—");
  });
  it("formats numbers and percentages", () => {
    expect(fmtNumber(0)).toBe("0");
    expect(fmtNumber(1234.5678)).toBe("1,235");
    expect(fmtPercent(100)).toBe("100%");
    expect(fmtPercent(56.89)).toBe("56.9%");
  });
  it("humanizes keys and levels", () => {
    expect(humanize("outlier_strategy")).toBe("Outlier strategy");
    expect(levelLabel("VERY_HIGH")).toBe("Very high");
    expect(superscript(-24)).toBe("⁻²⁴");
  });
});
