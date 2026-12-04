"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef } from "react";
import { Spark } from "@/components/layout/spark";
import { FloatField } from "@/components/ui/float-field";
import { Typewriter } from "@/components/ui/typewriter";
import { useMotion } from "@/hooks/use-gsap";
import { gsap } from "@/lib/gsap";
import { AppPreview } from "./app-preview";

const LINES = ["Experience analysis", "you can verify"];

export function Hero() {
  const root = useRef<HTMLElement>(null);
  const tilt = useRef<HTMLDivElement>(null);
  // Pointer parallax: the product card leans a few degrees toward the cursor.
  useEffect(() => {
    const card = tilt.current, host = root.current;
    if (!card || !host || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const rx = gsap.quickTo(card, "rotationX", { duration: 0.8, ease: "power3.out" });
    const ry = gsap.quickTo(card, "rotationY", { duration: 0.8, ease: "power3.out" });
    const move = (e: PointerEvent) => { const r = host.getBoundingClientRect(); ry(((e.clientX - r.left) / r.width - 0.5) * 7); rx(-((e.clientY - r.top) / r.height - 0.5) * 5); };
    const leave = () => { rx(0); ry(0); };
    host.addEventListener("pointermove", move);
    host.addEventListener("pointerleave", leave);
    return () => { host.removeEventListener("pointermove", move); host.removeEventListener("pointerleave", leave); };
  }, []);

  useMotion(root, (el) => {
    const tl = gsap.timeline({ defaults: { ease: "power3.out" } });
    tl.fromTo(el.querySelectorAll("[data-word]"), { yPercent: 110 }, { yPercent: 0, duration: 0.9, stagger: 0.07 })
      .fromTo(el.querySelectorAll("[data-fade]"), { y: 16, opacity: 0 }, { y: 0, opacity: 1, duration: 0.7, stagger: 0.1 }, "-=0.55")
      .fromTo(el.querySelector("[data-preview]"), { y: 70, opacity: 0, scale: 0.97 }, { y: 0, opacity: 1, scale: 1, duration: 1.1 }, "-=0.5");
  });

  return (
    <section ref={root} id="home" className="relative overflow-hidden bg-surface">
      <div className="mesh" aria-hidden><i /><i /><i /></div>
      <FloatField density={70} />
      <div className="relative mx-auto max-w-6xl px-5 pb-16 pt-36 text-center sm:pt-44">
        <div data-fade data-reveal className="mx-auto mb-8 flex w-fit items-center gap-2.5 text-[22px] font-medium tracking-tight text-fg"><Spark className="size-7" />RADA</div>
        <h1 className="display text-[clamp(2.6rem,7.4vw,6rem)] text-fg">
          {LINES.map((line) => (
            <span key={line} className="block">
              {line.split(" ").map((w, i) => (
                <span key={`${w}-${i}`} className="mr-[0.22em] inline-block overflow-hidden pb-[0.1em] align-top"><span data-word className="inline-block">{w}</span></span>
              ))}
            </span>
          ))}
        </h1>
        <p data-fade data-reveal className="mx-auto mt-8 h-8 max-w-2xl text-lg text-muted sm:text-xl">
          <Typewriter phrases={["Computed, not guessed.", "Independently verified.", "Traceable to your data.", "Honest about uncertainty."]} />
        </p>
        <div data-fade data-reveal className="mt-10 flex flex-wrap items-center justify-center gap-3">
          <Link href="/signin" className="group shine inline-flex h-12 items-center gap-2 rounded-full bg-action px-7 text-[15px] font-medium text-action-fg transition-transform hover:scale-[1.04]">
            Start analyzing <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
          </Link>
          <Link href="#features" className="inline-flex h-12 items-center rounded-full border border-border-strong bg-surface px-7 text-[15px] font-medium text-fg transition-colors hover:bg-hover">See how it works</Link>
        </div>
        <div data-fade data-reveal className="mx-auto mt-14 max-w-md rounded-3xl border border-border bg-surface-2/80 p-5 text-left backdrop-blur">
          <p className="text-[15px] font-medium text-fg">Bring a CSV or Excel file</p>
          <p className="mt-1 text-sm text-muted">Upload, ask in plain language, and open the evidence behind every answer.</p>
        </div>
      </div>
      <div data-preview data-reveal className="relative px-5 pb-36" style={{ perspective: "1400px" }}><div ref={tilt} className="bob will-change-transform"><AppPreview /></div></div>
    </section>
  );
}
