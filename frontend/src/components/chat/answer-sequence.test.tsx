// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { buildQueryScript } from "@/lib/query/script";
import type { ExecutionRecord } from "@/lib/query/record";
import { AnswerSequence } from "./answer-sequence";

function mockMatchMedia(reduce: boolean) {
  window.matchMedia = ((q: string) => ({ matches: reduce && q.includes("reduce"), media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, onchange: null, dispatchEvent: () => false })) as typeof window.matchMedia;
}
beforeEach(() => { localStorage.clear(); mockMatchMedia(false); vi.useFakeTimers(); });
afterEach(() => { cleanup(); vi.useRealTimers(); });

const now = () => new Date().toISOString();
/** Timers chain through React effects, so advance in small steps and let each update flush. */
const play = (ms: number) => { for (let t = 0; t < ms; t += 100) act(() => { vi.advanceTimersByTime(100); }); };
const view = (id: string, createdAt: string) => render(
  <AnswerSequence id={id} createdAt={createdAt} steps={["Load dataset", "Compute total"]} paragraphs={["You asked about totals.", "So: Search had the highest total."]}><p>TECHNICAL CARD</p></AnswerSequence>,
);

describe("AnswerSequence", () => {
  it("plays steps, streams the explanation, and only then reveals the technical result", () => {
    view("q:1", now());
    expect(screen.queryByText("TECHNICAL CARD")).toBeNull();
    expect(screen.getByText("Load dataset")).toBeTruthy();
    play(600);
    expect(screen.getByText("Compute total")).toBeTruthy();
    expect(screen.queryByText("TECHNICAL CARD")).toBeNull();
    play(1700);  // text phase has begun and is only partly shown
    expect(screen.queryByText("TECHNICAL CARD")).toBeNull();
    play(8000);
    expect(screen.getByText("TECHNICAL CARD")).toBeTruthy();
    expect(screen.getAllByText(/Search had the highest total/).length).toBeGreaterThan(0); // the explanation stays in the chat
  });

  it("can be skipped and is remembered so it does not replay", () => {
    const { unmount } = view("q:2", now());
    fireEvent.click(screen.getByRole("button", { name: /skip animation/i }));
    expect(screen.getByText("TECHNICAL CARD")).toBeTruthy();
    unmount();
    view("q:2", now());
    expect(screen.getByText("TECHNICAL CARD")).toBeTruthy(); // seen: shown immediately
  });

  it("shows everything at once for older answers and for reduced motion", () => {
    view("q:old", new Date(Date.now() - 60 * 60_000).toISOString());
    expect(screen.getByText("TECHNICAL CARD")).toBeTruthy();
    cleanup();
    mockMatchMedia(true);
    view("q:3", now());
    expect(screen.getByText("TECHNICAL CARD")).toBeTruthy();
  });
});

describe("buildQueryScript", () => {
  const rec = (over: Record<string, unknown> = {}) => ({
    question: "Which channel had the highest revenue?", status: "verified", plan: { operation: "group_aggregate" }, method: { name: "sum of revenue by channel", formula: "", assumptions: [], policies: {} },
    columns_used: [{ name: "channel", type: "categorical" }, { name: "revenue", type: "numeric" }], accounting: { rows_total: 12, rows_after_filters: 10, rows_used: 10, excluded: { filtered_out: 2 } },
    steps: [{ id: "s1", kind: "dataset", label: "Load dataset (12 rows)", detail: {}, rows_in: null, rows_out: 12, columns: [] }, { id: "s2", kind: "filter", label: "Keep rows where cancelled = false", detail: {}, rows_in: 12, rows_out: 10, columns: [] }, { id: "s3", kind: "result", label: "done", detail: {}, rows_in: null, rows_out: null, columns: [] }],
    validation: { status: "verified", checks: [{ name: "a", passed: true, detail: "", independent: true }, { name: "b", passed: true, detail: "", independent: false }], plan_issues: [] },
    explanation: { text: "Search had the highest total revenue: 900.", source: "deterministic", verified: true, rejected: [] }, limitations: [], ...over,
  }) as unknown as ExecutionRecord;

  it("is assembled only from the stored record", () => {
    const s = buildQueryScript(rec());
    expect(s.paragraphs[0]).toContain("Which channel had the highest revenue?");
    expect(s.paragraphs[0]).toContain("sum of revenue by channel");
    expect(s.paragraphs[1]).toContain("channel and revenue");
    expect(s.paragraphs[1]).toContain("10 of the 12 rows");
    expect(s.paragraphs[1]).toContain("cancelled = false");
    expect(s.paragraphs[2]).toContain("2 consistency checks");
    expect(s.paragraphs.at(-1)).toBe("So: Search had the highest total revenue: 900.");
    expect(s.steps).toEqual(["Load dataset (12 rows)", "Keep rows where cancelled = false", "Verified independently (2/2 checks)"]);
  });

  it("never presents a number when verification failed, and passes unsupported explanations through", () => {
    const failed = buildQueryScript(rec({ status: "verification_failed", validation: { status: "verification_failed", checks: [{ name: "a", passed: false, detail: "", independent: true }], plan_issues: [] } }));
    expect(failed.paragraphs.join(" ")).toMatch(/won't show you a number/);
    expect(failed.paragraphs.join(" ")).not.toContain("900");
    const unsupported = buildQueryScript(rec({ status: "unsupported", plan: null, explanation: { text: "There is no column called 'region'.", source: "interpreter", verified: true, rejected: [] } }));
    expect(unsupported.paragraphs.at(-1)).toBe("There is no column called 'region'.");
  });
});

describe("buildQueryScript for the why-comparison", () => {
  it("introduces the comparison and states the multiple-comparison rule before the finding", () => {
    const rec = {
      question: "Why is Price range highest in Alpha?", status: "verified", plan: { operation: "compare_group", group_by: "City", group_value: "Alpha", metric: "Price range" },
      accounting: { rows_total: 500, rows_after_filters: 500, rows_used: 500, excluded: {} }, steps: [], columns_used: [], limitations: [],
      validation: { status: "verified", checks: [{ name: "a", passed: true, detail: "", independent: true }], plan_issues: [] },
      explanation: { text: "In Alpha, Votes is higher (80 vs 30 elsewhere, effect size +7.50).", source: "deterministic", verified: true, rejected: [] },
    } as unknown as ExecutionRecord;
    const s = buildQueryScript(rec);
    expect(s.paragraphs[0]).toContain("Now the “why”");
    expect(s.paragraphs[0]).toContain("Alpha");
    expect(s.paragraphs[1]).toMatch(/multiple-comparison correction/);
    expect(s.paragraphs.at(-1)).toBe("So: In Alpha, Votes is higher (80 vs 30 elsewhere, effect size +7.50).");
    expect(s.steps).toContain("Verified independently (1/1 checks)");
  });
});
