"use client";

import { X } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { cn } from "@/lib/utils/cn";

/** Native <dialog> modal: focus trap, Esc to close and aria-modal come for free. Can be nested. */
export function Modal({ open, onClose, title, subtitle, children, footer, size = "lg", className }: {
  open: boolean; onClose: () => void; title: string; subtitle?: ReactNode; children: ReactNode; footer?: ReactNode; size?: "md" | "lg" | "xl"; className?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  const w = { md: "max-w-2xl", lg: "max-w-4xl", xl: "max-w-6xl" }[size];
  return (
    <dialog ref={ref} aria-labelledby={id} onClose={onClose} onClick={(e) => { if (e.target === ref.current) onClose(); }}
      className={cn("m-auto hidden max-h-[92dvh] w-[calc(100%-1.5rem)] flex-col overflow-hidden open:flex rounded-3xl border border-border bg-surface p-0 text-fg shadow-[0_30px_90px_rgb(18_19_23/0.25)] backdrop:bg-black/40 backdrop:backdrop-blur-sm", w, className)}>
      {open && (
        <>
          <header className="flex items-start justify-between gap-4 border-b border-border px-6 py-4">
            <div className="min-w-0"><h2 id={id} className="truncate text-lg font-medium tracking-tight">{title}</h2>{subtitle && <div className="mt-0.5 text-xs text-muted">{subtitle}</div>}</div>
            <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg p-2 text-muted hover:bg-hover hover:text-fg"><X className="size-4" aria-hidden /></button>
          </header>
          <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">{children}</div>
          {footer && <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-border bg-surface-2/50 px-6 py-3.5">{footer}</footer>}
        </>
      )}
    </dialog>
  );
}
