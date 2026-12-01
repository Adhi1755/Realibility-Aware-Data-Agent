"use client";

import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { cn } from "@/lib/utils/cn";

export type TabItem = { id: string; label: string; badge?: ReactNode; content: ReactNode };

/** Accessible tabs (roving tabindex, arrow/Home/End keys). Only the active panel is mounted. */
export function Tabs({ items, label, defaultId, className }: { items: TabItem[]; label: string; defaultId?: string; className?: string }) {
  const [active, setActive] = useState(defaultId ?? items[0]?.id);
  const uid = useId();
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});

  const move = (e: KeyboardEvent, index: number) => {
    const last = items.length - 1;
    const next = e.key === "ArrowRight" ? (index + 1) % items.length : e.key === "ArrowLeft" ? (index - 1 + items.length) % items.length : e.key === "Home" ? 0 : e.key === "End" ? last : -1;
    if (next < 0) return;
    e.preventDefault();
    const item = items[next];
    if (item) { setActive(item.id); refs.current[item.id]?.focus(); }
  };
  const current = items.find((i) => i.id === active) ?? items[0];

  return (
    <div className={cn("overflow-hidden rounded-2xl border border-border bg-surface shadow-soft", className)}>
      <div role="tablist" aria-label={label} className="flex gap-1 overflow-x-auto border-b border-border bg-surface-2/60 px-2 pt-2">
        {items.map((t, i) => (
          <button key={t.id} ref={(el) => { refs.current[t.id] = el; }} role="tab" type="button" id={`${uid}-tab-${t.id}`} aria-selected={t.id === active} aria-controls={`${uid}-panel-${t.id}`}
            tabIndex={t.id === active ? 0 : -1} onClick={() => setActive(t.id)} onKeyDown={(e) => move(e, i)}
            className={cn("flex shrink-0 items-center gap-2 rounded-t-xl border-b-2 px-4 py-2.5 text-sm font-medium transition-colors",
              t.id === active ? "border-accent bg-surface text-fg" : "border-transparent text-muted hover:text-fg")}>
            {t.label}{t.badge}
          </button>
        ))}
      </div>
      {current && (
        <div role="tabpanel" id={`${uid}-panel-${current.id}`} aria-labelledby={`${uid}-tab-${current.id}`} tabIndex={0} className="p-5 text-sm text-muted">
          {current.content}
        </div>
      )}
    </div>
  );
}
