"use client";

import { AlertTriangle, CheckCircle2, RotateCcw, ShieldCheck, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { KeyValue, Section } from "@/components/ui/section";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/ui/state";
import { Tabs } from "@/components/ui/tabs";
import { useExecution, useRerunExecution } from "@/hooks/use-execution";
import { asRecord, cell, EXCLUSION_LABEL, STATUS, type Check, type ExecutionRecord } from "@/lib/query/record";
import type { ExecutionRead, QueryRerunResponse } from "@/types/api";
import { AnswerSequence } from "@/components/chat/answer-sequence";
import { buildQueryScript } from "@/lib/query/script";
import { ProvenanceGraph } from "./provenance-graph";
import { ResultChart } from "./result-chart";

type ResultTableData = NonNullable<NonNullable<ExecutionRecord["result"]>["table"]>;

function ResultTable({ table }: { table: ResultTableData }) {
  return (
    <div className="overflow-x-auto rounded-xl border border-border">
      <table className="w-full text-left text-xs">
        <thead className="bg-surface-2/70 text-faint"><tr>{table.columns.map((c) => <th key={c} scope="col" className="px-3 py-2 font-medium">{c.replaceAll("_", " ")}</th>)}</tr></thead>
        <tbody>{table.rows.map((r, i) => <tr key={i} className="border-t border-border">{r.map((v, j) => <td key={j} className="tabular px-3 py-2 text-fg">{cell(v)}</td>)}</tr>)}</tbody>
      </table>
      {table.truncated && <p className="border-t border-border px-3 py-1.5 text-[11px] text-faint">Only the first rows are shown.</p>}
    </div>
  );
}

function ResultTab({ rec }: { rec: ExecutionRecord }) {
  const res = rec.result;
  if (!res) return <p>No result was produced for this question.</p>;
  if (res.kind === "association") {
    return (
      <div>
        <Section title="How to read this">
          <ul className="list-disc space-y-1.5 pl-5 text-[13px] leading-relaxed">
            <li><span className="font-medium text-fg">r</span> runs from −1 to +1. The sign gives the direction; the size gives the strength (below 0.1 negligible, 0.1–0.3 weak, 0.3–0.5 moderate, above 0.5 strong).</li>
            <li><span className="font-medium text-fg">The 95% interval</span> is the range of values consistent with the data. A narrow interval means a more precise estimate.</li>
            <li><span className="font-medium text-fg">The p-value</span> shows how surprising this r would be if there were no association. Below 0.05 is conventionally called significant — it says nothing about importance.</li>
            <li>Correlation is association only. It does not show that one variable causes the other.</li>
          </ul>
        </Section>
        {res.table && <Section title="Statistics table"><ResultTable table={res.table} /></Section>}
      </div>
    );
  }
  return (
    <div>
      {res.chart && <Section title="Chart" hint={`${res.chart.y_label} by ${res.chart.x_label}. Drawn from the verified result table.`}><ResultChart chart={res.chart} /></Section>}
      {res.table && <Section title="Data table"><ResultTable table={res.table} /></Section>}
    </div>
  );
}

function MethodTab({ rec }: { rec: ExecutionRecord }) {
  const acc = rec.accounting;
  const excluded = Object.entries(acc?.excluded ?? {});
  return (
    <div>
      {rec.method && (
        <Section title="Calculation">
          <KeyValue rows={[{ label: "Method", value: rec.method.name }, { label: "Formula", value: rec.method.formula, mono: true }]} />
        </Section>
      )}
      <Section title="Data used" hint="Columns read from your dataset.">
        <div className="overflow-x-auto rounded-xl border border-border">
          <table className="w-full text-left text-xs"><thead className="bg-surface-2/70 text-faint"><tr><th className="px-3 py-2 font-medium">Column</th><th className="px-3 py-2 font-medium">Type</th></tr></thead>
            <tbody>{rec.columns_used.map((c) => <tr key={c.name} className="border-t border-border"><td className="px-3 py-2 font-mono text-fg">{c.name}</td><td className="px-3 py-2">{c.type}</td></tr>)}</tbody></table>
        </div>
      </Section>
      {acc && (
        <Section title="Rows" hint="Every row is accounted for: total = used + excluded.">
          <KeyValue rows={[
            { label: "In the dataset", value: acc.rows_total.toLocaleString() },
            { label: "After filters", value: acc.rows_after_filters.toLocaleString() },
            { label: "Used in the result", value: <strong>{acc.rows_used.toLocaleString()}</strong> },
            ...excluded.map(([k, v]) => ({ label: `Excluded: ${EXCLUSION_LABEL[k] ?? k}`, value: v.toLocaleString() })),
          ]} />
        </Section>
      )}
      {rec.steps.length > 0 && (
        <Section title="Steps">
          <ol className="space-y-2">
            {rec.steps.map((s, i) => (
              <li key={s.id} className="flex gap-3 text-[13px]">
                <span className="grid size-5 shrink-0 place-items-center rounded-full bg-accent-soft text-[11px] font-semibold text-accent">{i + 1}</span>
                <span className="text-fg">{s.label}{s.rows_in != null && s.rows_out != null && s.rows_in !== s.rows_out ? <span className="text-faint"> · {s.rows_in.toLocaleString()} → {s.rows_out.toLocaleString()} rows</span> : null}</span>
              </li>
            ))}
          </ol>
        </Section>
      )}
      {rec.method && rec.method.assumptions.length > 0 && <Section title="Assumptions"><ul className="list-disc space-y-1 pl-5 text-[13px]">{rec.method.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></Section>}
      {rec.method && Object.keys(rec.method.policies).length > 0 && <Section title="Data-handling rules"><ul className="list-disc space-y-1 pl-5 text-[13px]">{Object.values(rec.method.policies).map((p) => <li key={p}>{p}</li>)}</ul></Section>}
      <Section title="Provenance">
        <KeyValue rows={[
          { label: "Dataset fingerprint", value: rec.dataset.fingerprint, mono: true },
          { label: "Engine version", value: rec.engine_version },
          { label: "Interpreted by", value: rec.interpreter.source === "llm" ? `Language model (${rec.interpreter.model})` : `Built-in rules${rec.interpreter.fallback_reason ? ` — ${rec.interpreter.fallback_reason}` : ""}` },
        ]} />
      </Section>
    </div>
  );
}

function CheckList({ checks }: { checks: Check[] }) {
  return (
    <ul className="divide-y divide-border rounded-xl border border-border">
      {checks.map((c) => (
        <li key={c.name} className="flex gap-3 px-4 py-3 text-[13px]">
          {c.passed ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-ok" aria-label="passed" /> : <XCircle className="mt-0.5 size-4 shrink-0 text-fail" aria-label="failed" />}
          <div className="min-w-0"><p className="font-medium capitalize text-fg">{c.name.replaceAll("_", " ")}</p><p className="mt-0.5 text-xs text-muted">{c.detail}</p></div>
        </li>
      ))}
    </ul>
  );
}

function VerificationTab({ rec }: { rec: ExecutionRecord }) {
  const { checks, plan_issues } = rec.validation;
  if (plan_issues.length) {
    return <Section title="Why this was not run" hint="The plan was rejected before any calculation."><ul className="list-disc space-y-1 pl-5 text-[13px]">{plan_issues.map((i) => <li key={i.field + i.code}><span className="font-mono text-xs">{i.field}</span>: {i.message}</li>)}</ul></Section>;
  }
  if (!checks.length) return <p>No calculation was run, so there is nothing to verify.</p>;
  const independent = checks.filter((c) => c.independent);
  const invariants = checks.filter((c) => !c.independent);
  const passed = checks.filter((c) => c.passed).length;
  return (
    <div>
      <p className="mb-5 text-[13px]"><strong className="text-fg">{passed} of {checks.length}</strong> checks passed. “Independent” checks recompute the figure with a separate implementation; the others test that the output is internally consistent.</p>
      {independent.length > 0 && <Section title="Independent recomputation"><CheckList checks={independent} /></Section>}
      {invariants.length > 0 && <Section title="Consistency checks"><CheckList checks={invariants} /></Section>}
    </div>
  );
}

function Reproduction({ out }: { out: QueryRerunResponse }) {
  const tone = out.mode === "reproduction" ? (out.reproduced ? "ok" : "fail") : out.mode === "not_reproducible" ? "warn" : "neutral";
  const title = { reproduction: out.reproduced ? "Reproduced exactly" : "Reproduction differs", rerun_on_different_data: "Re-run on different data", not_reproducible: "Cannot be reproduced" }[out.mode];
  return (
    <div role="status" className="rounded-xl border border-border bg-surface p-4 text-[13px]">
      <Badge tone={tone}>{title}</Badge>
      <p className="mt-2 text-muted">{out.reason}</p>
      {out.mode !== "not_reproducible" && <p className="tabular mt-1 text-fg">Original: {cell(out.original_value)} · New: {cell(out.new_value)}</p>}
    </div>
  );
}

const fmtP = (p: number) => (p < 0.0001 ? "< 0.0001" : p.toFixed(4));
const cap = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);

/** Correlation results as labelled figures instead of one long sentence. */
function AssociationFigures({ extra }: { extra: Record<string, unknown> }) {
  const r = extra["r"] as number, p = extra["p_value"] as number, n = extra["n"] as number;
  const ci = extra["ci95"] as [number, number] | null;
  const [a, b] = extra["variables"] as [string, string];
  const sig = extra["significant"] as boolean;
  const tiles = [
    { label: "Correlation (r)", value: r.toFixed(3), hint: `${cap(String(extra["strength"]))}, ${String(extra["direction"])}` },
    { label: "95% confidence interval", value: ci ? `${ci[0].toFixed(3)} to ${ci[1].toFixed(3)}` : "—", hint: "Range of plausible values" },
    { label: "p-value", value: fmtP(p), hint: sig ? "Significant at 0.05" : "Not significant at 0.05" },
    { label: "Sample size (n)", value: n.toLocaleString(), hint: "Complete pairs" },
  ];
  return (
    <section aria-label="Key figures">
      <h3 className="text-xs font-semibold text-faint">Key figures</h3>
      <p className="mt-1 text-[13px] text-muted"><span className="font-medium text-fg">{a}</span> vs <span className="font-medium text-fg">{b}</span> · {cap(String(extra["method"]))} correlation</p>
      <dl className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {tiles.map((t) => (
          <div key={t.label} className="rounded-xl border border-border bg-surface-2/50 px-4 py-3">
            <dt className="text-xs text-muted">{t.label}</dt>
            <dd className={`tabular mt-1 whitespace-nowrap font-semibold tracking-tight text-fg ${t.value.length > 12 ? "text-[15px] leading-7" : "text-lg"}`}>{t.value}</dd>
            <dd className="mt-0.5 text-[11px] text-faint">{t.hint}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function AnswerView({ execution, onEscalate, narrated }: { execution: ExecutionRead; onEscalate?: (question: string) => void; narrated?: boolean }) {
  const rec = asRecord(execution.record);
  const rerun = useRerunExecution(execution.id);
  const info = STATUS[rec.status] ?? STATUS["unsupported"]!;
  const res = rec.result;
  const failed = rec.status === "verification_failed";
  const headline = res?.headline;
  const checks = rec.validation.checks;
  const passed = checks.filter((c) => c.passed).length;
  const excludedRows = Object.values(rec.accounting?.excluded ?? {}).reduce((a, b) => a + b, 0) - (rec.accounting?.excluded["filtered_out"] ?? 0);

  const tabs = [
    ...(res && !failed ? [{ id: "result", label: "Result", content: <ResultTab rec={rec} /> }] : []),
    ...(rec.status !== "unsupported" ? [{ id: "method", label: "Method", content: <MethodTab rec={rec} /> }] : []),
    { id: "verification", label: "Verification", badge: checks.length ? <Badge tone={passed === checks.length ? "ok" : "fail"}>{passed}/{checks.length}</Badge> : undefined, content: <VerificationTab rec={rec} /> },
    ...(rec.steps.length > 0 ? [{ id: "lineage", label: "Lineage", content: <Section title="Data truth graph" hint="Built from this answer’s stored execution record."><ProvenanceGraph executionId={execution.id} /></Section> }] : []),
  ];

  return (
    <div className="space-y-4">
      <div className="overflow-hidden rounded-2xl border border-border bg-surface shadow-soft">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-surface-2/50 px-5 py-3">
          <Badge tone={info.tone} icon={failed ? <XCircle className="size-3.5" aria-hidden /> : rec.status.startsWith("verified") || rec.status === "statistical_evidence" ? <ShieldCheck className="size-3.5" aria-hidden /> : <AlertTriangle className="size-3.5" aria-hidden />}>{info.label}</Badge>
          <span className="text-xs text-muted">{info.blurb}</span>
        </div>

        <div className="space-y-5 p-5 sm:p-6">
          <section aria-labelledby={`sum-${execution.id}`}>
            <h3 id={`sum-${execution.id}`} className="text-xs font-semibold text-faint">{narrated ? "Technical result" : "Summary"}</h3>
            {failed ? (
              <p role="alert" className="mt-1.5 text-sm text-fail">RADA computed a result but its independent checks disagreed, so it is not shown. See the Verification tab to find out which check failed.</p>
            ) : narrated ? null : (
              <p className="mt-1.5 text-[15px] leading-7 text-fg">{rec.explanation.text || "No answer text was produced."}</p>
            )}
            {rec.interpreter.note && <p className="mt-2 text-xs text-muted">{rec.interpreter.note}</p>}
          </section>

          {!failed && res?.kind === "association" && <AssociationFigures extra={res.extra} />}
          {!failed && res?.kind !== "association" && headline && (
            <section aria-label="Key figure">
              <h3 className="text-xs font-semibold text-faint">Key figure</h3>
              <div className="mt-2 rounded-xl border border-accent/25 bg-accent-soft px-4 py-3"><p className="text-xs text-accent">{headline.label}</p><p className="tabular mt-0.5 text-2xl font-semibold tracking-tight text-fg">{headline.display}</p></div>
            </section>
          )}

          {!failed && (rec.accounting || checks.length > 0) && (
            <dl className="flex flex-wrap gap-x-8 gap-y-2 border-t border-border pt-4 text-xs">
              {rec.accounting && <div><dt className="text-faint">Rows used</dt><dd className="tabular mt-0.5 text-sm font-semibold text-fg">{rec.accounting.rows_used.toLocaleString()} <span className="font-normal text-faint">of {rec.accounting.rows_total.toLocaleString()}</span></dd></div>}
              {excludedRows > 0 && <div><dt className="text-faint">Excluded (data quality)</dt><dd className="tabular mt-0.5 text-sm font-semibold text-warn">{excludedRows.toLocaleString()}</dd></div>}
              {checks.length > 0 && <div><dt className="text-faint">Verification</dt><dd className={`tabular mt-0.5 text-sm font-semibold ${passed === checks.length ? "text-ok" : "text-fail"}`}>{passed} / {checks.length} checks passed</dd></div>}
              <div><dt className="text-faint">Dataset</dt><dd className="mt-0.5 font-mono text-sm text-fg">{rec.dataset.fingerprint.slice(0, 10)}…</dd></div>
            </dl>
          )}

          {rec.limitations.length > 0 && !failed && (
            <section aria-label="Limitations">
              <h3 className="text-xs font-semibold text-faint">Limitations and notes</h3>
              <ul className="mt-2 space-y-2 rounded-xl border border-warn/30 bg-warn/[0.05] p-3.5 text-[13px] leading-relaxed text-muted">
                {rec.limitations.map((l) => <li key={l} className="flex gap-2.5"><AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warn" aria-hidden />{l}</li>)}
              </ul>
            </section>
          )}
        </div>
      </div>

      <Tabs label="Answer details" items={tabs} defaultId={failed ? "verification" : tabs[0]?.id} />

      {rec.plan && (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="secondary" loading={rerun.isPending} onClick={() => rerun.mutate(undefined)} icon={<RotateCcw className="size-3.5" aria-hidden />}>Re-run to reproduce</Button>
          {onEscalate && res?.kind === "association" && <Button size="sm" variant="ghost" onClick={() => onEscalate(rec.question)}>Test how robust this is (full analysis)</Button>}
        </div>
      )}
      {rerun.data && <Reproduction out={rerun.data} />}
      {rerun.isError && <p role="alert" className="text-xs text-fail">The re-run failed. Please try again.</p>}
    </div>
  );
}

export function QueryAnswer({ executionId, onEscalate }: { executionId: string; onEscalate?: (question: string) => void }) {
  const q = useExecution(executionId);
  if (q.isPending) return <Skeleton className="h-40 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const rec = asRecord(q.data.record);
  const script = buildQueryScript(rec);
  return (
    <AnswerSequence id={`q:${executionId}`} createdAt={q.data.created_at} steps={script.steps} paragraphs={script.paragraphs}>
      <AnswerView execution={q.data} onEscalate={onEscalate} narrated />
    </AnswerSequence>
  );
}
