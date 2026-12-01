import { Eyebrow } from "@/components/ui/card";

export function Contrast() {
  return (
    <section className="border-t border-border">
      <div className="mx-auto grid max-w-6xl gap-10 px-5 py-24 md:grid-cols-2">
        <div>
          <Eyebrow>A typical AI analyst</Eyebrow>
          <p className="mt-5 font-mono text-sm text-muted">DATA → AI → ANSWER</p>
          <p className="mt-4 max-w-sm text-sm leading-relaxed text-muted">One analysis, one answer. If a different reasonable choice would have flipped the result, you never find out.</p>
        </div>
        <div>
          <Eyebrow>RADA</Eyebrow>
          <p className="mt-5 font-mono text-sm text-fg">DATA → AI ANALYST → MULTIPLE VALID ANALYSES → AUDIT → RELIABILITY → SENSITIVITY → ANSWER</p>
          <p className="mt-4 max-w-md text-sm leading-relaxed text-muted">
            Here is the answer, how much it moves when reasonable choices change, what could change it, what the auditor found, and how reproducible it is.
          </p>
        </div>
      </div>
    </section>
  );
}
