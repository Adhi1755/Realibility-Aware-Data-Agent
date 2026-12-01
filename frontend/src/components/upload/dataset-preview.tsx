import { Card, Eyebrow } from "@/components/ui/card";
import type { CsvPreview } from "@/lib/utils/csv-preview";
import { fmtNumber, fmtPercent } from "@/lib/utils/format";
import type { DatasetProfile } from "@/types/api";

export function DatasetPreview({ profile, sample }: { profile: DatasetProfile; sample: CsvPreview | null }) {
  return (
    <div className="space-y-4">
      {sample && sample.header.length > 0 && (
        <Card className="overflow-hidden">
          <div className="px-6 pb-3 pt-5"><Eyebrow>Dataset preview</Eyebrow><p className="mt-1 text-xs text-faint">First {sample.rows.length} rows of your file (read in your browser).</p></div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-max text-left text-sm">
              <caption className="sr-only">First rows of the uploaded dataset</caption>
              <thead><tr className="border-y border-border bg-surface-2/60">{sample.header.map((h) => <th key={h} scope="col" className="px-4 py-2.5 font-mono text-xs font-medium text-muted">{h}</th>)}</tr></thead>
              <tbody>
                {sample.rows.map((r, i) => (
                  <tr key={i} className="border-b border-border/60 last:border-0">
                    {sample.header.map((_, c) => <td key={c} className="tabular max-w-48 truncate px-4 py-2 text-fg/90">{r[c] ?? ""}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <Card className="overflow-hidden">
        <div className="px-6 pb-3 pt-5"><Eyebrow>Column profile</Eyebrow><p className="mt-1 text-xs text-faint">As profiled by the backend.</p></div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-max text-left text-sm">
            <caption className="sr-only">Column profile</caption>
            <thead><tr className="border-y border-border bg-surface-2/60 text-xs text-muted">
              {["Column", "Type", "Missing", "Unique", "Min", "Median", "Max"].map((h) => <th key={h} scope="col" className="px-4 py-2.5 font-medium">{h}</th>)}
            </tr></thead>
            <tbody>
              {profile.columns.map((c) => (
                <tr key={c.name} className="border-b border-border/60 last:border-0">
                  <td className="px-4 py-2 font-mono text-xs">{c.name}</td>
                  <td className="px-4 py-2 text-muted">{c.inferred_type}</td>
                  <td className="tabular px-4 py-2 text-muted">{fmtPercent(c.missing_pct)}</td>
                  <td className="tabular px-4 py-2 text-muted">{c.unique_count}</td>
                  <td className="tabular px-4 py-2">{c.numeric ? fmtNumber(c.numeric.min, 4) : "—"}</td>
                  <td className="tabular px-4 py-2">{c.numeric ? fmtNumber(c.numeric.median, 4) : "—"}</td>
                  <td className="tabular px-4 py-2">{c.numeric ? fmtNumber(c.numeric.max, 4) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
