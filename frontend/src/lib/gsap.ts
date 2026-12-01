"use client";

import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";

let registered = false;
export function registerGsap() {
  if (registered || typeof window === "undefined") return;
  gsap.registerPlugin(useGSAP, ScrollTrigger);
  registered = true;
}
registerGsap();

export { gsap, ScrollTrigger, useGSAP };

/** Motion presets: short, controlled, never springy. */
export const EASE = { out: "power3.out", inOut: "power2.inOut", soft: "power2.out" } as const;
export const DUR = { fast: 0.25, base: 0.5, slow: 0.8 } as const;

export const MOTION_OK = "(prefers-reduced-motion: no-preference)";
