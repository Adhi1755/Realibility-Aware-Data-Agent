"use client";

import { Database, GitBranch, ShieldCheck, Sigma } from "lucide-react";
import { useRef, type ReactNode } from "react";
import { Spark } from "@/components/layout/spark";
import { useMotion } from "@/hooks/use-gsap";
import { gsap } from "@/lib/gsap";

const CHIPS = [
  { icon: ShieldCheck, label: "Verified answers" },
  { icon: Sigma, label: "Reliability analysis" },
  { icon: Database, label: "Data quality" },
  { icon: GitBranch, label: "Evidence trail" },
];

/** Claude-style home: greeting, the input in the middle of the screen, quick-start chips beneath it. */
export function EmptyState({ greeting, uploading, onPickFile, children }: { greeting: string; uploading: boolean; onPickFile: () => void; children: ReactNode }) {
  const root = useRef<HTMLDivElement>(null);
  useMotion(root, (el) => {
    gsap.fromTo(el.querySelectorAll("[data-in]"), { y: 14, opacity: 0 }, { y: 0, opacity: 1, duration: 0.6, ease: "power3.out", stagger: 0.08 });
  });
  return (
    <div ref={root} className="mx-auto flex w-full max-w-3xl flex-col items-center px-4 text-center">
      <div data-in className="mb-7 flex items-center gap-3.5">
        <Spark spinning className="size-10 shrink-0 [animation-duration:16s]" />
        <h2 className="display text-[clamp(1.8rem,3.4vw,2.6rem)]"><span className="text-aurora">{greeting}</span></h2>
      </div>
      <p data-in className="mb-8 max-w-md text-sm text-muted">Attach a CSV or Excel file, then ask in plain language. Every answer comes with the evidence behind it.</p>
      <div data-in className="w-full">{children}</div>
      <ul data-in className="mt-6 flex flex-wrap justify-center gap-2.5">
        {CHIPS.map(({ icon: Icon, label }) => (
          <li key={label}>
            <button type="button" onClick={onPickFile} disabled={uploading} title="Add a dataset to try this"
              className="inline-flex items-center gap-2 rounded-full border border-border-strong bg-surface px-4 py-2 text-sm text-muted transition-colors hover:border-accent hover:bg-accent-soft hover:text-fg disabled:opacity-60">
              <Icon className="size-4 text-accent" aria-hidden />{label}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
