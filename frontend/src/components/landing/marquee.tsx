const ITEMS = ["Verified answers", "Independent recomputation", "Data truth graph", "Reproducible reruns", "Honest uncertainty", "Reliability multiverse", "Dataset preview", "Row-level accounting", "Explanation checks", "Allowlisted operations"];

/** Endless ticker of what RADA does (content duplicated once so the loop is seamless). */
export function Marquee() {
  return (
    <div className="marquee-wrap overflow-hidden border-y border-border bg-surface py-5 [mask-image:linear-gradient(90deg,transparent,#000_12%,#000_88%,transparent)]" aria-label="Capabilities">
      <div className="marquee" aria-hidden>
        {[...ITEMS, ...ITEMS].map((t, i) => (
          <span key={i} className="mx-6 inline-flex items-center gap-6 whitespace-nowrap text-[15px] font-medium text-muted">{t}<span className="size-1.5 rounded-full bg-accent" /></span>
        ))}
      </div>
      <p className="sr-only">{ITEMS.join(", ")}</p>
    </div>
  );
}
