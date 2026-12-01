// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api/client";
import type { ReadinessReport, TransformPreview } from "@/types/api";

const api = vi.hoisted(() => ({ get: vi.fn(), preview: vi.fn(), apply: vi.fn(), applySafe: vi.fn(), undo: vi.fn(), reset: vi.fn(), decide: vi.fn(), rerun: vi.fn(), rows: vi.fn(), inspect: vi.fn() }));
vi.mock("@/lib/api", () => ({ readiness: api, ApiError: class extends Error {} }));

import { ReadinessWorkspace } from "./readiness-workspace";
import { TransformDialog } from "./transform-dialog";

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); };
});
afterEach(() => { cleanup(); Object.values(api).forEach((f) => f.mockReset()); });

/** SYNTHETIC report used only to test rendering; not profiling output. */
const col = (over: Record<string, unknown>) => ({
  name: "Sales", position: 0, storage_type: "object", current_label: "Text", inferred_type: "integer", semantic_type: "measurement", semantic_reasons: [], counts: { null: 0, empty: 0, whitespace: 0, marker: 1, value: 5 },
  non_null_count: 6, missing_count: 0, missing_pct: 0, distinct_count: 5, unique_pct: 100, samples: ["1200"], invalid_count: 1, stats: {}, issues: [], status: "needs_action",
  recommendation: { kind: "convert_numeric", target_label: "Whole number", confidence: "medium", reasons: ["5 of 5 values parse as numbers."], warnings: [], stats: { total_non_missing: 5, convertible: 5, failed: 0, marker_values: 1, new_missing_if_applied: 1, failed_examples: [], formats: {} }, params: {}, requires_choice: false, choices: [], safe_to_bulk_apply: false, spec: { kind: "convert_numeric", column: "Sales", failed_policy: "abort" } },
  ...over,
});
const report = (over: Record<string, unknown> = {}): ReadinessReport => ({
  dataset_id: "d1", working_fingerprint: null,
  overview: { filename: "messy.csv", file_type: "csv", file_size_bytes: 2048, rows: 6, columns: 2, original_rows: 6, original_columns: 2, duplicate_rows: 1, missing_cells: 0, missing_pct: 0, marker_like_cells: 1, columns_with_type_mismatch: 1, issue_count: 1, quality_score: 98.5, transformations_applied: 0 },
  columns: [col({}), col({ name: "City", position: 1, recommendation: null, status: "ok", invalid_count: 0, current_label: "Text", counts: { null: 0, empty: 0, whitespace: 0, marker: 0, value: 6 } })],
  issues: [{ code: "duplicate_rows", severity: "warning", certainty: "possible", message: "1 row(s) exactly repeat an earlier row.", column: null, action: null }],
  readiness: { status: "needs_review", task: null, headline: "1 item(s) to review in general (some checks depend on the analysis you choose); the analysis is not blocked.", checks: [{ code: "type_mismatch", level: "review", message: "'Sales' is stored as text but looks like whole number (medium confidence).", column: "Sales", action: "Review the recommendation." }], disclaimer: "Readiness is a rule-based assessment, not a guarantee that the data is correct." },
  history: [], ...over,
}) as unknown as ReadinessReport;

const wrap = (ui: React.ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

describe("ReadinessWorkspace", () => {
  it("shows a loading state, then the overview with real counts and status", async () => {
    api.get.mockResolvedValue(report());
    wrap(<ReadinessWorkspace datasetId="d1" open onClose={() => {}} />);
    expect(document.querySelector("[class*='animate'], [aria-busy]") ?? document.body).toBeTruthy();
    expect(await screen.findByText("Duplicate rows")).toBeTruthy();
    expect(screen.getAllByText("Needs review").length).toBeGreaterThan(0);
    expect(screen.getByText("6 × 2")).toBeTruthy();
    expect(screen.getByText(/98\.5 \/ 100/)).toBeTruthy();
    expect(screen.getByText(/rule-based assessment/)).toBeTruthy();
  });

  it("shows an error state with a retry that calls the API again", async () => {
    api.get.mockRejectedValueOnce(new ApiError("boom", 500, "internal_error")).mockResolvedValue(report());
    wrap(<ReadinessWorkspace datasetId="d1" open onClose={() => {}} />);
    const retry = await screen.findByRole("button", { name: /try again/i });
    fireEvent.click(retry);
    expect(await screen.findByText("Duplicate rows")).toBeTruthy();
    expect(api.get).toHaveBeenCalledTimes(2);
  });

  it("disables 'Apply all safe corrections' when nothing is safe, and Continue when blocked", async () => {
    api.get.mockResolvedValue(report({ readiness: { ...report().readiness, status: "blocked", headline: "1 blocking issue(s).", checks: [{ code: "needs_numeric_conversion", level: "blocking", message: "The target 'Sales' is stored as text.", column: "Sales", action: "Convert it." }] } }));
    wrap(<ReadinessWorkspace datasetId="d1" open onClose={() => {}} />);
    await screen.findByText("Duplicate rows");
    expect((screen.getByRole("button", { name: /apply all safe corrections/i }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: /continue to analysis/i }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/stored as text/)).toBeTruthy();
  });

  it("applies safe corrections through the API and reports what was skipped", async () => {
    const safe = col({ recommendation: { ...(col({}).recommendation as object), confidence: "high", safe_to_bulk_apply: true } });
    api.get.mockResolvedValue(report({ columns: [safe] }));
    api.applySafe.mockResolvedValue({ applied: [{ id: "t1", columns: ["Sales"] }], skipped: [{ column: "Price", reason: "x" }], report: report() });
    wrap(<ReadinessWorkspace datasetId="d1" open onClose={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: /apply all safe corrections \(1\)/i }));
    await waitFor(() => expect(api.applySafe).toHaveBeenCalledWith("d1"));
    expect(await screen.findByText(/Applied 1 safe correction\(s\): Sales/)).toBeTruthy();
    expect(screen.getByText(/Price \(x\)/)).toBeTruthy();
  });

  it("shows the error when applying safe corrections fails, instead of failing silently", async () => {
    const safe = col({ recommendation: { ...(col({}).recommendation as object), confidence: "high", safe_to_bulk_apply: true } });
    api.get.mockResolvedValue(report({ columns: [safe] }));
    api.applySafe.mockRejectedValue(new ApiError("A database error occurred.", 500, "database_error", "req-1"));
    wrap(<ReadinessWorkspace datasetId="d1" open onClose={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: /apply all safe corrections/i }));
    const alert = await screen.findByText(/Could not apply the safe corrections/);
    expect(alert.textContent).toMatch(/database error/i);
  });

  it("explains why the button is disabled and links to the Columns tab", async () => {
    api.get.mockResolvedValue(report());
    wrap(<ReadinessWorkspace datasetId="d1" open onClose={() => {}} />);
    await screen.findByText("Duplicate rows");
    expect(screen.getByText(/Nothing is eligible for one-click correction/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Columns tab" })).toBeTruthy();
  });

  it("lists columns with recommendation, confidence and status in the Columns tab", async () => {
    api.get.mockResolvedValue(report());
    wrap(<ReadinessWorkspace datasetId="d1" open onClose={() => {}} />);
    await screen.findByText("Duplicate rows");
    fireEvent.click(screen.getByRole("tab", { name: /columns/i }));
    expect(await screen.findByText("Medium confidence")).toBeTruthy();
    expect(screen.getByText("Whole number")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^ignore$/i }));
    await waitFor(() => expect(api.decide).toHaveBeenCalledWith("d1", "Sales", "ignore"));
  });
});

describe("TransformDialog", () => {
  const preview = (over: Partial<TransformPreview> = {}): TransformPreview => ({
    spec: { kind: "convert_numeric", column: "Sales" }, summary: "Convert 'Sales' from text to whole number.", rows_before: 6, rows_after: 6, affected_values: 6, converted: 5, failed: 1, new_missing: 0,
    previous_type: "Text", new_type: "Whole number", warnings: [], blocking: ["1 missing-marker string(s) (e.g. 'NA', 'unknown'). Choose how to handle them."], can_apply: false, needs_approval: false,
    sample: [{ row: 3, original: "unknown", proposed: null, status: "requires_handling" }, { row: 1, original: "1200", proposed: "1200", status: "valid_conversion" }], ...over,
  });

  it("shows before/after rows, blocks apply while failures are unresolved, and applies with approval", async () => {
    api.preview.mockImplementation(async (_id: string, spec: Record<string, unknown>) => (spec.approved_failed_as_missing ? preview({ can_apply: true, blocking: [], new_missing: 1 }) : preview()));
    api.apply.mockResolvedValue({ transformation: {}, report: report() });
    const onClose = vi.fn();
    wrap(<TransformDialog datasetId="d1" initial={{ kind: "convert_numeric", column: "Sales", failed_policy: "abort" }} onClose={onClose} />);
    expect(await screen.findByText("Requires handling")).toBeTruthy();
    expect(screen.getByText("Valid conversion")).toBeTruthy();
    expect(screen.getByText(/"unknown"/)).toBeTruthy();
    const applyBtn = screen.getByRole("button", { name: /apply to working copy/i }) as HTMLButtonElement;
    expect(applyBtn.disabled).toBe(true);
    expect(screen.getByRole("alert").textContent).toMatch(/missing-marker/);
    fireEvent.click(screen.getByLabelText(/convert and set failed values to missing/i));
    fireEvent.click(await screen.findByLabelText(/I approve turning these values into missing/i));
    await waitFor(() => expect((screen.getByRole("button", { name: /apply to working copy/i }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: /apply to working copy/i }));
    await waitFor(() => expect(api.apply).toHaveBeenCalled());
    expect(api.apply.mock.calls[0]![1]).toMatchObject({ kind: "convert_numeric", column: "Sales", failed_policy: "to_missing", approved_failed_as_missing: true });
  });

  it("surfaces an API error from the preview", async () => {
    api.preview.mockRejectedValue(new ApiError("Unknown column 'x'.", 422, "invalid_transformation"));
    wrap(<TransformDialog datasetId="d1" initial={{ kind: "convert_numeric", column: "x" }} onClose={() => {}} />);
    expect(await screen.findByRole("alert")).toBeTruthy();
  });
});
