import type { HTMLAttributes } from "react";
import { cn } from "@/lib/utils/cn";

export function Card({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("rounded-2xl border border-border bg-surface", className)} {...rest} />;
}

export function CardHeader({ eyebrow, title, aside, className }: { eyebrow?: string; title: string; aside?: React.ReactNode; className?: string }) {
  return (
    <div className={cn("flex items-start justify-between gap-4", className)}>
      <div>
        {eyebrow && <p className="mb-1 text-[13px] text-muted">{eyebrow}</p>}
        <h3 className="font-serif text-xl text-fg">{title}</h3>
      </div>
      {aside}
    </div>
  );
}

/** A small, quiet section label (sentence case; deliberately not a shouty uppercase tag). */
export function Eyebrow({ children, className }: { children: React.ReactNode; className?: string }) {
  return <p className={cn("text-[13px] font-medium text-muted", className)}>{children}</p>;
}
