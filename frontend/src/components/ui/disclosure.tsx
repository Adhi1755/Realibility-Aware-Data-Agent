"use client";

import { ChevronRight } from "lucide-react";
import { useId, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils/cn";

export function Disclosure({
  title, children, defaultOpen = false, meta, className,
}: { title: ReactNode; children: ReactNode; defaultOpen?: boolean; meta?: ReactNode; className?: string }) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  return (
    <div className={cn("rounded-xl border border-border bg-surface-2/50", className)}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center gap-2 px-4 py-3 text-left text-sm font-medium text-fg hover:bg-hover"
      >
        <ChevronRight className={cn("size-4 text-muted transition-transform duration-200", open && "rotate-90")} aria-hidden />
        <span className="flex-1">{title}</span>
        {meta}
      </button>
      {open && (
        <div id={id} role="region" className="border-t border-border px-4 py-4 text-sm text-muted">
          {children}
        </div>
      )}
    </div>
  );
}
