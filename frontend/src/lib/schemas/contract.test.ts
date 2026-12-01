import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api/client";
import { parseReport, parseStatus } from "./contract";
import { parseComparison, parseRepro } from "./comparison";
import { supportingSentence } from "@/lib/utils/report-copy";
import report from "@/test/fixtures/report.json";
import status from "@/test/fixtures/status.json";
import rerunJob from "@/test/fixtures/rerun-job.json";

// The fixtures are REAL responses captured from the running backend (not hand-written).
describe("API contract guards", () => {
  it("accepts a real report and a real status", () => {
    expect(parseReport(report).headline.reliability_score).toBeGreaterThan(0);
    expect(parseStatus(status).workflow_state).toBe("completed");
  });

  it("fails loudly with contract_mismatch when a field the UI needs disappears", () => {
    const broken = structuredClone(report) as Record<string, unknown>;
    delete (broken.headline as Record<string, unknown>).reliability_score;
    try {
      parseReport(broken);
      throw new Error("should have thrown");
    } catch (e) {
      expect(e).toBeInstanceOf(ApiError);
      expect((e as ApiError).code).toBe("contract_mismatch");
      expect((e as ApiError).details).toMatchObject({ path: "headline.reliability_score" });
    }
  });

  it("rejects non-finite numbers", () => {
    const broken = structuredClone(report) as { headline: { reliability_score: unknown } };
    broken.headline.reliability_score = "91";
    expect(() => parseReport(broken)).toThrow(ApiError);
  });

  it("narrows the untyped rerun comparison and reproducibility metadata", () => {
    const cmp = parseComparison(rerunJob.comparison);
    expect(cmp?.reproduced).toBe(true);
    expect(parseComparison({ reproduced: "yes" })).toBeNull();
    const meta = parseRepro(rerunJob.reproducibility);
    expect(meta.dataset?.sha256).toMatch(/^[0-9a-f]{64}$/);
    expect(meta.environment?.libraries?.pandas).toBeTruthy();
    expect(parseRepro(null)).toEqual({});
  });
});

describe("report copy derives only from backend numbers", () => {
  it("states the supporting count exactly as reported", () => {
    const r = parseReport(report);
    const h = r.headline;
    expect(supportingSentence(r)).toContain(`${h.supporting_runs} / ${h.total_runs}`);
    const partial = { ...r, headline: { ...h, supporting_runs: 20, valid_runs: 28, total_runs: 30 } };
    expect(supportingSentence(partial)).toBe("20 of 28 valid specifications support a positive conclusion. 2 of 30 specifications were excluded as invalid.");
  });
});
