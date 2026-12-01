"use client";

import { useEffect, useRef } from "react";
import { cn } from "@/lib/utils/cn";

type P = { x: number; y: number; len: number; w: number; a: number; speed: number; sway: number; phase: number; color: string; alpha: number };

const COLORS = ["#4285f4", "#1a56db", "#8ab4f8", "#a8c7fa", "#5b8def"];

/**
 * Antigravity-style particle field: tiny blue dashes that drift upward and are gently pushed away from the pointer.
 * Canvas only; paused off-screen or when the tab is hidden; drawn once, static, under prefers-reduced-motion.
 */
export function FloatField({ density = 60, className }: { density?: number; className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const parent = canvas?.parentElement;
    if (!canvas || !parent) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let w = 0, h = 0, raf = 0, visible = true;
    const mouse = { x: -9999, y: -9999 };
    let parts: P[] = [];

    const seed = () => {
      parts = Array.from({ length: Math.round((density * (w * h)) / (1280 * 720)) }, () => ({
        x: Math.random() * w, y: Math.random() * h, len: 5 + Math.random() * 9, w: 1.6 + Math.random() * 1.4,
        a: Math.random() * Math.PI, speed: 0.12 + Math.random() * 0.4, sway: 0.2 + Math.random() * 0.6, phase: Math.random() * 6.28,
        color: COLORS[Math.floor(Math.random() * COLORS.length)]!, alpha: 0.35 + Math.random() * 0.55,
      }));
    };
    const resize = () => {
      const r = parent.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = r.width; h = r.height;
      canvas.width = w * dpr; canvas.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      seed();
      draw(0);
    };
    const draw = (t: number) => {
      ctx.clearRect(0, 0, w, h);
      for (const p of parts) {
        const dx = p.x - mouse.x, dy = p.y - mouse.y, d2 = dx * dx + dy * dy;
        let ox = 0, oy = 0;
        if (d2 < 140 * 140) { const d = Math.sqrt(d2) || 1; const f = (140 - d) / 140; ox = (dx / d) * f * 38; oy = (dy / d) * f * 38; }
        ctx.save();
        ctx.translate(p.x + Math.sin(t / 1800 + p.phase) * p.sway * 8 + ox, p.y + oy);
        ctx.rotate(p.a + Math.sin(t / 2600 + p.phase) * 0.35);
        ctx.globalAlpha = p.alpha;
        ctx.fillStyle = p.color;
        ctx.beginPath();
        ctx.roundRect(-p.len / 2, -p.w / 2, p.len, p.w, p.w / 2);
        ctx.fill();
        ctx.restore();
      }
    };
    const tick = (t: number) => {
      if (visible && !document.hidden) {
        for (const p of parts) { p.y -= p.speed; if (p.y < -10) { p.y = h + 10; p.x = Math.random() * w; } }
        draw(t);
      }
      raf = requestAnimationFrame(tick);
    };
    const move = (e: PointerEvent) => { const r = parent.getBoundingClientRect(); mouse.x = e.clientX - r.left; mouse.y = e.clientY - r.top; };
    const leave = () => { mouse.x = mouse.y = -9999; };

    const ro = new ResizeObserver(resize);
    ro.observe(parent);
    const io = new IntersectionObserver(([e]) => { visible = !!e?.isIntersecting; });
    io.observe(parent);
    resize();
    if (!reduce) {
      parent.addEventListener("pointermove", move);
      parent.addEventListener("pointerleave", leave);
      raf = requestAnimationFrame(tick);
    }
    return () => {
      cancelAnimationFrame(raf); ro.disconnect(); io.disconnect();
      parent.removeEventListener("pointermove", move); parent.removeEventListener("pointerleave", leave);
    };
  }, [density]);

  return <canvas ref={ref} aria-hidden className={cn("pointer-events-none absolute inset-0 size-full", className)} />;
}
