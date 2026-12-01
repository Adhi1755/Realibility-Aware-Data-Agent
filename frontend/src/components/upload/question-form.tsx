"use client";

import { ArrowRight, ChevronDown } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  defaultQuestionForm, MAX_SPECS_LIMIT, MIN_SPECS, OUTLIER_OPTIONS, questionSchema, SE_OPTIONS, type QuestionForm,
} from "@/lib/schemas/question";
import { cn } from "@/lib/utils/cn";
import type { DatasetProfile } from "@/types/api";

export function CheckGroup<T extends string>({
  legend, options, value, onChange,
}: { legend: string; options: readonly { value: T; label: string }[]; value: T[]; onChange: (v: T[]) => void }) {
  return (
    <fieldset>
      <legend className="mb-2 text-sm font-medium">{legend}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((o) => {
          const on = value.includes(o.value);
          return (
            <label key={o.value} className={cn("flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5 text-sm has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent", on ? "border-accent/50 bg-accent-soft text-fg" : "border-border-strong text-muted hover:text-fg")}>
              <input type="checkbox" className="accent-[var(--color-accent)]" checked={on}
                onChange={() => onChange(on ? value.filter((v) => v !== o.value) : [...value, o.value])} />
              {o.label}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

export function QuestionFormCard({
  profile, submitting, error, onSubmit,
}: { profile: DatasetProfile; submitting: boolean; error?: React.ReactNode; onSubmit: (form: QuestionForm) => void }) {
  const [form, setForm] = useState<QuestionForm>(defaultQuestionForm);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [advanced, setAdvanced] = useState(false);
  const numeric = profile.columns.filter((c) => c.inferred_type === "numeric").map((c) => c.name);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = questionSchema.safeParse(form);
    if (!parsed.success) {
      setErrors(Object.fromEntries(parsed.error.issues.map((i) => [String(i.path[0]), i.message])));
      setAdvanced((a) => a || parsed.error.issues.some((i) => i.path[0] !== "question"));
      return;
    }
    setErrors({});
    onSubmit(parsed.data);
  };

  return (
    <form onSubmit={submit} noValidate>
      <Card className="p-6 sm:p-8">
        <label htmlFor="question" className="text-2xl font-semibold tracking-tight">What do you want to know?</label>
        <textarea
          id="question" rows={3} value={form.question} maxLength={2000}
          onChange={(e) => setForm({ ...form, question: e.target.value })}
          aria-invalid={!!errors.question} aria-describedby="question-help question-error"
          placeholder="Does advertising expenditure significantly affect sales?"
          className="mt-4 w-full resize-none rounded-xl border border-border-strong bg-bg px-4 py-3 text-base outline-none placeholder:text-faint focus:border-accent"
        />
        <p id="question-help" className="mt-2 text-sm text-muted">RADA will determine an appropriate analytical approach.</p>
        {errors.question && <p id="question-error" role="alert" className="mt-2 text-sm text-fail">{errors.question}</p>}

        <button type="button" onClick={() => setAdvanced((a) => !a)} aria-expanded={advanced} aria-controls="advanced"
          className="mt-6 inline-flex items-center gap-1.5 text-sm text-muted hover:text-fg">
          <ChevronDown className={cn("size-4 transition-transform", advanced && "rotate-180")} aria-hidden /> Advanced
        </button>

        {advanced && (
          <div id="advanced" className="mt-4 space-y-6 rounded-xl border border-border bg-bg/50 p-5">
            <div>
              <label htmlFor="maxRuns" className="mb-2 block text-sm font-medium">Maximum specifications</label>
              <input id="maxRuns" type="number" inputMode="numeric" min={MIN_SPECS} max={MAX_SPECS_LIMIT} value={form.maxRuns}
                onChange={(e) => setForm({ ...form, maxRuns: Number(e.target.value) })} aria-invalid={!!errors.maxRuns}
                className="tabular h-10 w-28 rounded-lg border border-border-strong bg-bg px-3 text-sm outline-none focus:border-accent" />
              {errors.maxRuns && <p role="alert" className="mt-1 text-sm text-fail">{errors.maxRuns}</p>}
            </div>
            <div>
              <CheckGroup legend="Outlier handling" options={OUTLIER_OPTIONS} value={form.outlierStrategies} onChange={(v) => setForm({ ...form, outlierStrategies: v })} />
              {errors.outlierStrategies && <p role="alert" className="mt-1 text-sm text-fail">{errors.outlierStrategies}</p>}
            </div>
            <div>
              <CheckGroup legend="Standard errors" options={SE_OPTIONS} value={form.standardErrors} onChange={(v) => setForm({ ...form, standardErrors: v })} />
              {errors.standardErrors && <p role="alert" className="mt-1 text-sm text-fail">{errors.standardErrors}</p>}
            </div>
            {numeric.length > 0 && (
              <CheckGroup legend="Candidate covariates to test (optional)" options={numeric.map((n) => ({ value: n, label: n }))} value={form.candidateCovariates}
                onChange={(v) => setForm({ ...form, candidateCovariates: v })} />
            )}
          </div>
        )}

        {error}
        <div className="mt-8"><Button type="submit" size="lg" loading={submitting}>Analyze <ArrowRight className="size-4" aria-hidden /></Button></div>
      </Card>
    </form>
  );
}
