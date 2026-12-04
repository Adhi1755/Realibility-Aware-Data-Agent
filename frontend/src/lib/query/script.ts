import { EXCLUSION_LABEL, type ExecutionRecord } from "./record";

export type Script = { steps: string[]; paragraphs: string[] };

const list = (xs: string[]) => (xs.length <= 1 ? (xs[0] ?? "") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);

/**
 * The conversational lead-in to an answer. Every sentence is assembled from the stored execution record
 * (question, method, columns, row accounting, checks, explanation) - nothing is invented.
 */
export function buildQueryScript(rec: ExecutionRecord): Script {
  const checks = rec.validation.checks;
  const passed = checks.filter((c) => c.passed).length;
  const answer = rec.explanation.text;
  if (!rec.plan || rec.status === "unsupported") {
    return { steps: ["Reading your question", "Matching it to the columns in your dataset"], paragraphs: [`I looked at your question — “${rec.question}”.`, answer || "I couldn't turn that into a calculation I can verify."] };
  }
  const p: string[] = [];
  const op = (rec.plan as { operation?: string; group_by?: string; group_value?: string } | null)?.operation;
  if (op === "compare_group") {
    const pl = rec.plan as { group_by: string; group_value: string };
    return {
      steps: ["Splitting rows into the winning group and everyone else", `Comparing ${rec.accounting?.rows_used?.toLocaleString() ?? ""} rows across the other columns`, "Correcting for testing many factors at once", ...(checks.length ? [`Verified independently (${passed}/${checks.length} checks)`] : [])],
      paragraphs: [
        `Now the “why”. I compared ${pl.group_value} with every other ${pl.group_by} group on all the other columns in your data, to see what stands out.`,
        "Because that means testing many factors at once, I only call a difference notable if it survives a multiple-comparison correction and is big enough to matter.",
        ...(rec.status === "verification_failed" ? ["My independent checks disagreed, so I won't show you these figures."] : answer ? [`So: ${answer}`] : []),
      ],
    };
  }
  p.push(`You asked: “${rec.question}”${rec.method ? ` — I read that as ${rec.method.name}.` : "."}`);
  const cols = rec.columns_used.map((c) => c.name);
  const acc = rec.accounting;
  if (acc) {
    const filters = (rec.steps ?? []).filter((s) => s.kind === "filter").map((s) => s.label.replace(/^Keep rows where /, ""));
    const excluded = Object.entries(acc.excluded).filter(([k]) => k !== "filtered_out");
    p.push(
      `To work it out I used ${list(cols)}, on ${acc.rows_used.toLocaleString()} of the ${acc.rows_total.toLocaleString()} rows` +
      `${filters.length ? ` (keeping only rows where ${filters.join(" and ")})` : ""}.` +
      `${excluded.length ? ` ${excluded.reduce((a, [, n]) => a + n, 0).toLocaleString()} row(s) were left out because of ${excluded.map(([k]) => EXCLUSION_LABEL[k] ?? k).join(" / ")} values.` : ""}`,
    );
  }
  if (rec.status === "verification_failed") p.push("Then I checked my own work with an independent method — and the checks disagreed, so I won't show you a number I can't stand behind.");
  else if (checks.length) p.push(`Then I recomputed it with a second, independent method and ran ${checks.length} consistency checks: ${passed === checks.length ? "they all agree" : `${passed} passed`}.`);
  if (rec.status === "insufficient_evidence") p.push(answer);
  else if (answer && rec.status !== "verification_failed") p.push(`So: ${answer}`);
  const steps = [...(rec.steps ?? []).filter((s) => s.kind !== "result").map((s) => s.label).slice(0, 5)];
  if (checks.length) steps.push(`Verified independently (${passed}/${checks.length} checks)`);
  return { steps, paragraphs: p.filter(Boolean) };
}

/**
 * The conversational lead-in to a reliability report. When the backend supplied a plain-language answer
 * (`headline.plain_answer`) that is what the user reads first; older stored reports fall back to a generic summary.
 */
export function buildReportScript(h: { total_runs: number; plain_answer?: string[] }, supporting: string): Script {
  const steps = ["Planned the analysis", `Ran ${h.total_runs} defensible versions of it`, "Audited every run independently", "Measured how stable the conclusion is"];
  if (h.plain_answer && h.plain_answer.length > 0) return { steps, paragraphs: h.plain_answer };
  return {
    steps,
    paragraphs: [
      `I didn't just run one model. I tested your question across ${h.total_runs} defensible analyses, changing the covariates, outlier handling and standard errors.`,
      supporting,
    ].filter(Boolean),
  };
}
