"use client";

import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { z } from "zod";
import { Badge } from "@/components/ui/badge";
import { Card, Eyebrow } from "@/components/ui/card";
import { PageSkeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/ui/state";
import { useProvenance } from "@/hooks/use-analysis-report";
import { METHOD_LABEL } from "@/lib/constants/labels";
import { parseRepro } from "@/lib/schemas/comparison";
import { fmtDate, fmtDuration, fmtP, fmtScore, fmtSigned, levelLabel } from "@/lib/utils/format";
import type { Provenance } from "@/types/api";

const generationSchema = z.object({ candidates: z.number(), selected: z.number(), truncated: z.boolean(), max_runs: z.number() }).loose();

function CopyHash({ label, value }: { label: string; value: string | null | undefined }) {
  const [done, setDone] = useState(false);
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border py-3 last:border-0">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="flex min-w-0 items-center gap-2">
        <code className="truncate font-mono text-xs text-fg" title={value ?? undefined}>{value ?? "—"}</code>
        {value && (
          <button type="button" aria-label={`Copy ${label}`} className="rounded p-1 text-muted hover:text-fg"
            onClick={async () => { try { await navigator.clipboard.writeText(value); setDone(true); setTimeout(() => setDone(false), 1500); } catch { /* clipboard unavailable */ } }}>
            {done ? <Check className="size-3.5 text-ok" aria-hidden /> : <Copy className="size-3.5" aria-hidden />}
          </button>
        )}
      </dd>
    </div>
  );
}

function Node({ n, title, children, last }: { n: number; title: string; children: React.ReactNode; last?: boolean }) {
  return (
    <li className="relative flex gap-5 pb-8 last:pb-0">
      {!last && <span aria-hidden className="absolute left-[15px] top-9 h-[calc(100%-2rem)] w-px bg-border-strong" />}
      <span className="grid size-8 shrink-0 place-items-center rounded-full border border-border-strong bg-surface-2 font-mono text-xs text-accent">{n}</span>
      <div className="min-w-0 flex-1 rounded-2xl border border-border bg-surface p-5">
        <h3 className="text-xs font-medium text-faint">{title}</h3>
        <div className="mt-2 text-sm text-muted">{children}</div>
      </div>
    </li>
  );
}

function Lineage({ p }: { p: Provenance }) {
  const total = p.runs.length;
  const done = p.runs.filter((r) => ["completed", "audited", "rejected"].includes(r.status)).length;
  const failed = p.runs.filter((r) => r.status === "failed").length;
  const verdicts = p.audits.reduce<Record<string, number>>((m, a) => ((m[a.verdict] = (m[a.verdict] ?? 0) + 1), m), {});
  const gen = generationSchema.safeParse(p.multiverse.config && typeof p.multiverse.config === "object" ? (p.multiverse.config as Record<string, unknown>).generation : null);
  const calc = p.reliability_calculation as { reliability_score?: number; classification?: string; calculated_at?: string } | null;
  const res = p.primary_analysis.result as { effect_estimate: number; p_value: number } | null;
  const d = p.dataset as { original_filename: string; row_count: number; column_count: number };

  return (
    <ol aria-label="Analytical lineage">
      <Node n={1} title="Dataset"><span className="text-fg">{d.original_filename}</span> · {d.row_count.toLocaleString()} rows × {d.column_count} columns{p.profile && <> · quality {fmtScore(p.profile.quality_score)}</>}</Node>
      <Node n={2} title="Question"><span className="text-base text-fg">{p.question}</span></Node>
      <Node n={3} title="Analysis plan">
        {p.plan ? <>
          <span className="text-fg">{METHOD_LABEL[p.plan.method] ?? p.plan.method}</span> · <span className="font-mono text-xs">{p.plan.predictor_variables.join(", ")} → {p.plan.target_variable}</span>
          {p.plan.covariates && p.plan.covariates.length > 0 && <> · covariates <span className="font-mono text-xs">{p.plan.covariates.join(", ")}</span></>}
          <p className="mt-2 text-xs text-faint">Proposed by {String((p.planner as { model?: string }).model ?? "the planner")}; validated against the dataset before use.</p>
        </> : "Not planned yet."}
      </Node>
      <Node n={4} title="Primary analysis">{res ? <>Effect <span className="tabular text-fg">{fmtSigned(res.effect_estimate, 4)}</span> · p = {fmtP(res.p_value)}</> : p.primary_analysis.status as string}</Node>
      <Node n={5} title="Specification generator">{gen.success ? <>{gen.data.selected} of {gen.data.candidates} candidate specifications selected{gen.data.truncated ? ` (capped at ${gen.data.max_runs})` : ""}. Variations are defined by the backend, not by the LLM.</> : "No specifications generated yet."}</Node>
      <Node n={6} title={`${total} specifications`}>{total ? <>Covariates, outlier handling and standard errors varied; each hashed and de-duplicated.</> : "—"}</Node>
      <Node n={7} title={`${done} executions`}>{total ? <>{done} completed{failed ? `, ${failed} failed` : ""} · {fmtDuration(p.runs.reduce((s, r) => s + (r.duration_ms ?? 0), 0))} total compute</> : "—"}</Node>
      <Node n={8} title={`${p.audits.length} audits`}>{p.audits.length ? <>{verdicts.PASS ?? 0} pass · {verdicts.PASS_WITH_WARNING ?? 0} pass with warning · {verdicts.FAIL ?? 0} fail</> : "—"}</Node>
      <Node n={9} title="Reliability report" last>
        {calc?.reliability_score != null ? <><span className="tabular text-fg">{fmtScore(calc.reliability_score)}</span> {calc.classification && <Badge className="ml-1">{levelLabel(calc.classification)}</Badge>} <span className="text-xs text-faint">calculated {fmtDate(calc.calculated_at, true)}</span></> : "Not calculated yet."}
      </Node>
    </ol>
  );
}

export function ProvenanceView({ id }: { id: string }) {
  const q = useProvenance(id);
  if (q.isPending) return <PageSkeleton label="Loading provenance" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const p = q.data;
  const latest = p.jobs.length ? p.jobs[p.jobs.length - 1]! : null;
  const meta = parseRepro(latest?.reproducibility);
  const libs = Object.entries(meta.environment?.libraries ?? p.environment.libraries ?? {}) as [string, string][];

  return (
    <div className="space-y-8">
      <header>
        <Eyebrow>Provenance</Eyebrow>
        <h1 className="mt-3 text-3xl font-normal sm:text-5xl">The complete analytical lineage</h1>
        <p className="mt-4 max-w-2xl text-muted">Every step from dataset to reliability score, with the hashes and environment needed to reproduce it.</p>
      </header>
      <Lineage p={p} />

      <Card className="p-6 sm:p-8">
        <Eyebrow>Reproducibility metadata</Eyebrow>
        <dl className="mt-4">
          <CopyHash label="Dataset SHA-256" value={meta.dataset?.sha256 ?? (p.dataset as { sha256?: string | null }).sha256} />
          <CopyHash label="Plan SHA-256" value={meta.plan_sha256} />
          <CopyHash label="Specification set SHA-256" value={meta.specification_set_sha256} />
          <div className="flex justify-between gap-3 border-b border-border py-3 text-sm"><dt className="text-muted">Seed</dt><dd className="tabular text-fg">{meta.seed ?? "—"}</dd></div>
          <div className="flex justify-between gap-3 py-3 text-sm"><dt className="text-muted">Python · app</dt><dd className="tabular text-fg">{meta.environment?.python ?? p.environment.python as string} · {meta.environment?.app_version ?? p.environment.app_version as string}</dd></div>
        </dl>
        {libs.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-2" aria-label="Library versions">
            {libs.map(([k, v]) => <span key={k} className="rounded-md border border-border bg-bg px-2 py-1 font-mono text-xs text-muted">{k} {v}</span>)}
          </div>
        )}
        <p className="mt-6 text-xs text-faint">The pipeline is deterministic for a fixed dataset, plan and configuration; the seed is recorded for future stochastic methods. LLM calls are the only non-deterministic parts.</p>
      </Card>
    </div>
  );
}
