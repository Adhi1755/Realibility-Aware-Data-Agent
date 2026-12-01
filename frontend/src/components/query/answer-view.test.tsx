// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ExecutionRead } from "@/types/api";
import { AnswerView } from "./answer-view";

afterEach(cleanup);

/** SYNTHETIC execution record used only to test rendering; it is not analysis output. */
const base = (over: Record<string, unknown>): ExecutionRead => ({
  id: "e1", dataset_id: "d1", dataset_fingerprint: "a".repeat(64), question: "q", status: "verified", engine_version: "1.0.0",
  rerun_of_id: null, reproduction: null, created_at: "2026-01-01T00:00:00Z",
  record: {
    engine_version: "1.0.0", executed_at: "", question: "q", status: "verified",
    interpreter: { source: "rules", fallback_reason: "no language model configured" },
    dataset: { id: "d1", fingerprint: "a".repeat(64) }, plan: { operation: "aggregate" },
    columns_used: [{ name: "revenue", type: "numeric" }], steps: [],
    accounting: { rows_total: 12, rows_after_filters: 12, rows_used: 12, excluded: {} },
    method: { name: "sum of revenue", formula: "Σ xᵢ", assumptions: [], policies: {} },
    result: { kind: "scalar", headline: { label: "sum of revenue", value: 1750, display: "1,750" }, table: null, chart: null, extra: {} },
    limitations: [], validation: { status: "verified", checks: [{ name: "value_recomputed", passed: true, detail: "ok", independent: true }], plan_issues: [] },
    explanation: { text: "The total revenue is 1,750.", source: "deterministic", verified: true, rejected: [] },
    ...over,
  },
}) as ExecutionRead;

const view = (e: ExecutionRead) =>
  render(<QueryClientProvider client={new QueryClient()}><AnswerView execution={e} /></QueryClientProvider>);

describe("AnswerView", () => {
  it("shows the verified answer, the metric and the verification summary", () => {
    view(base({}));
    expect(screen.getByText("Verified")).toBeTruthy();
    expect(screen.getByText("The total revenue is 1,750.")).toBeTruthy();
    expect(screen.getByText("1,750")).toBeTruthy();
    expect(screen.getByText("1 / 1 checks passed")).toBeTruthy();
    expect(screen.getByRole("tab", { name: /verification/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /re-run to reproduce/i })).toBeTruthy();
  });

  it("never shows numbers or prose when verification failed", () => {
    view(base({ status: "verification_failed", result: null, explanation: { text: "", source: "none", verified: false, rejected: [] },
      validation: { status: "verification_failed", checks: [{ name: "value_recomputed", passed: false, detail: "mismatch", independent: true }], plan_issues: [] } }));
    expect(screen.getByText("Verification failed")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toMatch(/not shown/);
    expect(screen.queryByText("1,750")).toBeNull();
    expect(screen.getByText("mismatch")).toBeTruthy(); // the failed check is open by default
  });

  it("explains an unsupported question without offering a re-run", () => {
    view(base({ status: "unsupported", plan: null, result: null, steps: [], columns_used: [], accounting: null, method: null,
      explanation: { text: "There is no column called 'region'.", source: "interpreter", verified: true, rejected: [] },
      validation: { status: "unsupported", checks: [], plan_issues: [] } }));
    expect(screen.getByText("Needs clarification")).toBeTruthy();
    expect(screen.getByText("There is no column called 'region'.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /re-run/i })).toBeNull();
  });

  it("lists data-quality limitations next to a limited result", () => {
    view(base({ status: "verified_with_limitations", limitations: ["2 value(s) in 'revenue' could not be read as numbers and were excluded."] }));
    expect(screen.getByText("Verified · data limits")).toBeTruthy();
    expect(screen.getByText(/could not be read as numbers/)).toBeTruthy();
  });

  it("shows a correlation as labelled key figures, not one long sentence", () => {
    view(base({
      status: "statistical_evidence",
      result: { kind: "association", headline: { label: "Pearson r", value: -0.147, display: "-0.147" }, table: null, chart: null,
        extra: { method: "pearson", r: -0.147, p_value: 0.00001, n: 9551, ci95: [-0.167, -0.127], direction: "negative", strength: "weak", variables: ["Restaurant ID", "Votes"], significant: true } },
      explanation: { text: "Restaurant ID and Votes show a weak negative pearson association.", source: "deterministic", verified: true, rejected: [] },
    }));
    expect(screen.getByText("Statistical evidence")).toBeTruthy();
    expect(screen.getByText("Correlation (r)")).toBeTruthy();
    expect(screen.getByText("-0.147")).toBeTruthy();
    expect(screen.getByText("-0.167 to -0.127")).toBeTruthy();
    expect(screen.getByText("< 0.0001")).toBeTruthy();
    expect(screen.getByText("9,551")).toBeTruthy();
    expect(screen.getByText("Weak, negative")).toBeTruthy();
  });
});
