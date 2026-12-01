"use client";

import { Check } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useReducedMotion } from "@/hooks/use-reduced-motion";
import { isFresh, narration } from "@/lib/chat/seen";
import { prose } from "./messages";

const STEP_MS = 480;
const WORD_MS = 26;

type Phase = "steps" | "text" | "done";

/**
 * Plays a live-feeling reply once: the steps tick off, the explanation streams in word by word, then the technical result
 * is revealed. Already-seen, older or reduced-motion answers render everything at once. The text always stays in the chat.
 */
export function AnswerSequence({ id, createdAt, steps, paragraphs, children }: { id: string; createdAt?: string; steps: string[]; paragraphs: string[]; children: ReactNode }) {
  const reduce = useReducedMotion();
  const animate = useMemo(() => !reduce && isFresh(createdAt) && !narration.seen(id), [id, createdAt, reduce]);
  const [phase, setPhase] = useState<Phase>(animate ? "steps" : "done");
  const [step, setStep] = useState(0);
  const [words, setWords] = useState(0);
  const tokens = useMemo(() => paragraphs.map((p) => p.split(/(\s+)/)), [paragraphs]);
  const total = useMemo(() => tokens.reduce((a, t) => a + t.filter((w) => w.trim()).length, 0), [tokens]);

  useEffect(() => {
    if (phase !== "steps") return;
    if (step >= steps.length) { const t = setTimeout(() => setPhase("text"), 350); return () => clearTimeout(t); }
    const t = setTimeout(() => setStep((s) => s + 1), STEP_MS);
    return () => clearTimeout(t);
  }, [phase, step, steps.length]);

  useEffect(() => {
    if (phase !== "text") return;
    if (words >= total) { const t = setTimeout(() => setPhase("done"), 300); return () => clearTimeout(t); }
    const t = setTimeout(() => setWords((w) => w + 1), WORD_MS);
    return () => clearTimeout(t);
  }, [phase, words, total]);

  useEffect(() => { if (phase === "done" && animate) narration.mark(id); }, [phase, animate, id]);

  const skip = () => { setStep(steps.length); setWords(total); setPhase("done"); narration.mark(id); };
  const playing = phase !== "done";

  // how many words of each paragraph are visible right now
  let budget = playing ? words : Infinity;
  const shown = tokens.map((parts) => {
    if (budget <= 0) return "";
    let out = "";
    for (const part of parts) {
      if (!part.trim()) { out += part; continue; }
      if (budget <= 0) break;
      out += part;
      budget -= 1;
    }
    return out;
  });

  return (
    <div className="space-y-4">
      {playing && steps.length > 0 && (
        <ol aria-hidden className="space-y-1.5 rounded-2xl border border-border bg-surface-2/50 px-4 py-3 text-[13px] text-muted">
          {steps.slice(0, step + (phase === "steps" ? 1 : 0)).map((s, i) => {
            const done = i < step;
            return (
              <li key={`${s}-${i}`} className="msg-in flex items-center gap-2.5">
                {done ? <span className="grid size-4 place-items-center rounded-full bg-ok/15 text-ok"><Check className="size-3" /></span> : <span className="size-4 animate-spin rounded-full border-2 border-accent border-t-transparent" />}
                <span className={done ? "text-muted" : "text-fg"}>{s}</span>
              </li>
            );
          })}
        </ol>
      )}
      {playing && phase === "steps" && <button type="button" onClick={skip} className="text-xs font-medium text-muted underline-offset-2 hover:text-fg hover:underline">Skip animation</button>}

      {(phase !== "steps" || !animate) && paragraphs.length > 0 && (
        <div>
          <span className="sr-only">{paragraphs.join(" ")}</span>
          <div aria-hidden className="space-y-2.5">
            {shown.map((t, i) => t && <p key={i} className={`${prose} ${i === shown.filter(Boolean).length - 1 && playing ? "caret" : ""}`}>{t}</p>)}
          </div>
          {playing && <button type="button" onClick={skip} className="mt-2 text-xs font-medium text-muted underline-offset-2 hover:text-fg hover:underline">Skip animation</button>}
        </div>
      )}

      {phase === "done" && <div className={animate ? "msg-in" : undefined} data-testid="technical-result">{children}</div>}
    </div>
  );
}
