"use client";

import { Fragment, useMemo, useState } from "react";
import { Skeleton } from "@/components/ui/skeleton";
import { describeError } from "@/components/ui/state";
import { useExecutionGraph } from "@/hooks/use-execution";
import { cn } from "@/lib/utils/cn";
import type { GraphNode } from "@/types/api";

const NODE_W = 168, NODE_H = 46, GAP_X = 44, GAP_Y = 14;
const TYPE_STYLE: Record<string, string> = {
  dataset: "border-accent/60 bg-accent-soft", column: "border-border-strong bg-surface", filter: "border-warn/50 bg-warn/10",
  transform: "border-border-strong bg-surface-2", calculation: "border-accent/60 bg-surface", result: "border-ok/60 bg-ok/10",
  chart: "border-border-strong bg-surface", validation: "border-ok/60 bg-surface",
};

/** Layered lineage layout computed from the stored graph: depth = longest path from the dataset node. */
function layout(nodes: GraphNode[], edges: { source: string; target: string }[]) {
  const depth = new Map<string, number>(nodes.map((n) => [n.id, 0]));
  for (let pass = 0; pass < nodes.length; pass++) {
    for (const e of edges) depth.set(e.target, Math.max(depth.get(e.target) ?? 0, (depth.get(e.source) ?? 0) + 1));
  }
  const layers = new Map<number, GraphNode[]>();
  for (const n of nodes) layers.set(depth.get(n.id)!, [...(layers.get(depth.get(n.id)!) ?? []), n]);
  const pos = new Map<string, { x: number; y: number }>();
  const rows = Math.max(...[...layers.values()].map((l) => l.length));
  layers.forEach((list, d) => list.forEach((n, i) => pos.set(n.id, {
    x: d * (NODE_W + GAP_X),
    y: i * (NODE_H + GAP_Y) + ((rows - list.length) * (NODE_H + GAP_Y)) / 2,
  })));
  return { pos, width: layers.size * (NODE_W + GAP_X) - GAP_X, height: rows * (NODE_H + GAP_Y) - GAP_Y };
}

function Detail({ node }: { node: GraphNode }) {
  const entries = Object.entries(node.detail).filter(([, v]) => v !== null && v !== undefined && v !== "");
  return (
    <div className="mt-3 rounded-lg border border-border bg-surface p-3 text-xs" aria-live="polite">
      <p className="font-medium text-fg"><span className="mr-2 rounded bg-hover px-1.5 py-0.5 uppercase tracking-wide text-faint">{node.type}</span>{node.label}</p>
      {entries.length > 0 && (
        <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
          {entries.map(([k, v]) => (<Fragment key={k}><dt className="text-faint">{k.replaceAll("_", " ")}</dt><dd className="break-all font-mono text-muted">{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd></Fragment>))}
        </dl>
      )}
    </div>
  );
}

export function ProvenanceGraph({ executionId }: { executionId: string }) {
  const q = useExecutionGraph(executionId, true);
  const [selected, setSelected] = useState<string>("dataset");
  const g = useMemo(() => (q.data ? layout(q.data.nodes, q.data.edges) : null), [q.data]);
  if (q.isPending) return <Skeleton className="h-32 w-full" />;
  if (q.isError || !q.data || !g) return <p role="alert" className="text-sm text-fail">{describeError(q.error).body}</p>;
  const node = q.data.nodes.find((n) => n.id === selected) ?? q.data.nodes[0];
  if (!node) return <p className="text-sm text-muted">This execution has no recorded steps.</p>;

  return (
    <div>
      <p className="mb-2 text-xs text-faint">Built from this answer&apos;s stored execution record. Select a step to inspect it.</p>
      <div className="overflow-x-auto pb-2">
        <div className="relative" style={{ width: g.width, height: g.height }}>
          <svg width={g.width} height={g.height} className="absolute inset-0" aria-hidden>
            {q.data.edges.map((e, i) => {
              const a = g.pos.get(e.source)!, b = g.pos.get(e.target)!;
              const x1 = a.x + NODE_W, y1 = a.y + NODE_H / 2, x2 = b.x, y2 = b.y + NODE_H / 2, mx = (x1 + x2) / 2;
              return <path key={i} d={`M${x1} ${y1} C${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`} fill="none" className="stroke-border-strong" strokeWidth={1.5} />;
            })}
          </svg>
          {q.data.nodes.map((n) => {
            const p = g.pos.get(n.id)!;
            return (
              <button key={n.id} type="button" onClick={() => setSelected(n.id)} aria-pressed={n.id === node.id}
                title={n.label} style={{ left: p.x, top: p.y, width: NODE_W, height: NODE_H }}
                className={cn("absolute overflow-hidden rounded-lg border px-2.5 text-left text-[11.5px] leading-tight text-fg transition-shadow hover:shadow-soft",
                  TYPE_STYLE[n.type] ?? "bg-surface", n.id === node.id && "ring-2 ring-accent")}>
                <span className="block text-[10px] uppercase tracking-wide text-faint">{n.type}</span>
                <span className="line-clamp-2">{n.label}</span>
              </button>
            );
          })}
        </div>
      </div>
      <Detail node={node} />
    </div>
  );
}
