"use client";

import { X } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { gsap, MOTION_OK } from "@/lib/gsap";

/** Side drawer on the native <dialog> element: focus trap, Esc to close and aria-modal come for free. */
export function Drawer({ open, onClose, title, children, side = "right", bare }: { open: boolean; onClose: () => void; title: string; children: ReactNode; side?: "left" | "right"; bare?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dlg = ref.current;
    if (!dlg) return;
    if (open && !dlg.open) {
      dlg.showModal();
      const mm = gsap.matchMedia();
      mm.add(MOTION_OK, () => {
        gsap.fromTo(dlg, { xPercent: side === "left" ? -8 : 8, opacity: 0 }, { xPercent: 0, opacity: 1, duration: 0.3, ease: "power3.out" });
      });
    } else if (!open && dlg.open) {
      dlg.close();
    }
  }, [open, side]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onClose={onClose}
      onClick={(e) => { if (e.target === ref.current) onClose(); }}
      className={bare ? (side === "left" ? "m-0 mr-auto h-dvh max-h-dvh w-full max-w-[20rem] overflow-hidden border-r border-border bg-transparent p-0 text-fg" : "m-0 ml-auto h-dvh max-h-dvh w-full max-w-xl overflow-hidden border-l border-border bg-surface p-0 text-fg") : "m-0 ml-auto h-dvh max-h-dvh w-full max-w-xl overflow-y-auto border-l border-border bg-surface p-0 text-fg"}
    >
      {bare ? (
        <>
          <h2 id={titleId} className="sr-only">{title}</h2>
          <div className="h-full">{open ? children : null}</div>
        </>
      ) : (
        <>
          <div className="sticky top-0 z-10 flex items-center justify-between border-b border-border bg-surface/95 px-6 py-4 backdrop-blur">
            <h2 id={titleId} className="text-base font-medium">{title}</h2>
            <button type="button" onClick={onClose} aria-label="Close" className="rounded-md p-1.5 text-muted hover:bg-hover hover:text-fg">
              <X className="size-4" aria-hidden />
            </button>
          </div>
          <div className="px-6 py-6">{open ? children : null}</div>
        </>
      )}
    </dialog>
  );
}
