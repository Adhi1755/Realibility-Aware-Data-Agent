"use client";

import { useSyncExternalStore } from "react";

const Q = "(prefers-reduced-motion: reduce)";
const mq = () => (typeof window !== "undefined" && typeof window.matchMedia === "function" ? window.matchMedia(Q) : null);

/** True when the user asked the OS for reduced motion (false where matchMedia is unavailable). */
export function useReducedMotion(): boolean {
  return useSyncExternalStore(
    (cb) => { const m = mq(); m?.addEventListener("change", cb); return () => m?.removeEventListener("change", cb); },
    () => mq()?.matches ?? false,
    () => false,
  );
}
