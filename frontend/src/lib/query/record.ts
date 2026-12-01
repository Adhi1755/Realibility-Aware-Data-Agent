import type { Tone } from "@/components/ui/badge";

/** Shape of ExecutionRead.record (the API types it as a free-form object; this mirrors app/engine/record.py). */
export type Check = { name: string; passed: boolean; detail: string; independent: boolean };
export type Step = { id: string; kind: string; label: string; detail: Record<string, unknown>; rows_in: number | null; rows_out: number | null; columns: string[] };
export type Chart = { type: "bar" | "line" | "histogram"; x_label: string; y_label: string; labels: string[]; values: (number | null)[] };
export type Table = { columns: string[]; rows: (string | number | boolean | null)[][]; truncated: boolean };
export type ExecutionRecord = {
  engine_version: string;
  executed_at: string;
  question: string;
  status: string;
  interpreter: { source: string; model?: string; fallback_reason?: string; note?: string };
  dataset: { id: string; filename?: string; fingerprint: string; version?: number };
  plan: Record<string, unknown> | null;
  columns_used: { name: string; type: string }[];
  steps: Step[];
  accounting: { rows_total: number; rows_after_filters: number; rows_used: number; excluded: Record<string, number> } | null;
  method: { name: string; formula: string; assumptions: string[]; policies: Record<string, string> } | null;
  result: { kind: string; headline: { label: string; value: unknown; display: string } | null; table: Table | null; chart: Chart | null; extra: Record<string, unknown> } | null;
  limitations: string[];
  validation: { status: string; checks: Check[]; plan_issues: { code: string; field: string; message: string }[] };
  explanation: { text: string; source: string; verified: boolean; rejected: unknown[] };
  clarification_needed?: boolean;
};

export const STATUS: Record<string, { label: string; tone: Tone; blurb: string }> = {
  verified: { label: "Verified", tone: "ok", blurb: "Recomputed independently; every check passed." },
  verified_with_limitations: { label: "Verified · data limits", tone: "warn", blurb: "Checks passed, but some rows were excluded as missing or invalid." },
  statistical_evidence: { label: "Statistical evidence", tone: "accent", blurb: "An association estimate with its uncertainty — not proof of cause." },
  insufficient_evidence: { label: "Insufficient evidence", tone: "neutral", blurb: "The data cannot support an answer to this question." },
  unsupported: { label: "Needs clarification", tone: "neutral", blurb: "This question could not be turned into a supported calculation." },
  verification_failed: { label: "Verification failed", tone: "fail", blurb: "A check failed, so no result is shown." },
};

export const EXCLUSION_LABEL: Record<string, string> = {
  filtered_out: "removed by filters", missing_metric: "missing value", invalid_metric: "not a valid number",
  missing_group: "missing category", missing_date: "missing or unreadable date", missing_pair: "incomplete pair", small_group: "in a group too small to rank",
};

export const asRecord = (r: unknown) => r as ExecutionRecord;
export const cell = (v: unknown) => (v === null || v === undefined ? "—" : typeof v === "number" ? (v !== 0 && Math.abs(v) < 0.0001 ? v.toExponential(2) : v.toLocaleString(undefined, { maximumFractionDigits: 4 })) : String(v));
