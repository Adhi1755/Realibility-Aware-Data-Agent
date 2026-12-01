"use client";

import { useEffect, useState } from "react";
import { usePrefersReducedMotion } from "@/hooks/use-gsap";

/** Types each phrase, holds, deletes, then moves on. Static first phrase under reduced motion. */
export function Typewriter({ phrases, className }: { phrases: string[]; className?: string }) {
  const reduce = usePrefersReducedMotion();
  const [i, setI] = useState(0);
  const [n, setN] = useState(0);
  const [deleting, setDeleting] = useState(false);
  const phrase = phrases[i % phrases.length] ?? "";

  useEffect(() => {
    if (reduce) return;
    const done = !deleting && n === phrase.length;
    const t = setTimeout(() => {
      if (done) setDeleting(true);
      else if (deleting && n === 0) { setDeleting(false); setI((x) => x + 1); }
      else setN((x) => x + (deleting ? -1 : 1));
    }, done ? 1600 : deleting ? 28 : 55);
    return () => clearTimeout(t);
  }, [n, deleting, phrase, reduce]);

  return <span className={className} aria-label={phrases[0]}><span aria-hidden className="caret">{reduce ? phrases[0] : phrase.slice(0, n)}</span></span>;
}
