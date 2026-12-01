"use client";

import { useRef, useSyncExternalStore, type DependencyList, type RefObject } from "react";
import { gsap, MOTION_OK, useGSAP } from "@/lib/gsap";

const REDUCE = "(prefers-reduced-motion: reduce)";

export function usePrefersReducedMotion(): boolean {
  return useSyncExternalStore(
    (cb) => {
      const mq = window.matchMedia(REDUCE);
      mq.addEventListener("change", cb);
      return () => mq.removeEventListener("change", cb);
    },
    () => window.matchMedia(REDUCE).matches,
    () => false,
  );
}

/**
 * Scoped GSAP effect that only runs when the user has not asked for reduced motion.
 * The callback receives the scope element; everything it creates is reverted on cleanup.
 */
export function useMotion(
  scope: RefObject<HTMLElement | null>,
  setup: (root: HTMLElement) => void,
  deps: DependencyList = [],
) {
  useGSAP(
    () => {
      const root = scope.current;
      if (!root) return;
      const mm = gsap.matchMedia();
      mm.add(MOTION_OK, () => setup(root));
      return () => mm.revert();
    },
    { scope, dependencies: [...deps], revertOnUpdate: true },
  );
}

/**
 * Count a number up from 0 once, writing straight to the DOM (no React re-render per frame).
 * The final value is rendered server-side / under reduced motion, and stays static afterwards.
 */
export function useCountUp<T extends HTMLElement>(value: number, opts: { decimals?: number; duration?: number; delay?: number } = {}) {
  const ref = useRef<T>(null);
  const { decimals = 2, duration = 1.4, delay = 0.15 } = opts;
  useGSAP(
    () => {
      const el = ref.current;
      if (!el) return;
      const fmt = (n: number) => n.toFixed(decimals);
      el.textContent = fmt(value);
      const mm = gsap.matchMedia();
      mm.add(MOTION_OK, () => {
        const state = { n: 0 };
        el.textContent = fmt(0);
        gsap.to(state, {
          n: value, duration, delay, ease: "power2.out",
          onUpdate: () => { el.textContent = fmt(state.n); },
          onComplete: () => { el.textContent = fmt(value); },
        });
      });
      return () => mm.revert();
    },
    { dependencies: [value, decimals], revertOnUpdate: true },
  );
  return ref;
}
