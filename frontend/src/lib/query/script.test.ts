import { describe, expect, it } from "vitest";
import { buildReportScript } from "./script";

describe("buildReportScript", () => {
  it("leads with the backend's plain-language answer", () => {
    const s = buildReportScript({ total_runs: 12, plain_answer: ["Yes. Higher ad spend goes with higher sales.", "I am very confident."] }, "12 / 12 agree.");
    expect(s.paragraphs).toEqual(["Yes. Higher ad spend goes with higher sales.", "I am very confident."]);
    expect(s.steps[1]).toContain("12");
  });

  it("falls back to the generic summary for older reports", () => {
    const s = buildReportScript({ total_runs: 12 }, "12 / 12 agree.");
    expect(s.paragraphs).toHaveLength(2);
    expect(s.paragraphs[1]).toBe("12 / 12 agree.");
  });
});
