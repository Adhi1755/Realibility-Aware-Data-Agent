"use client";

import { ArrowRight, Menu, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useSession } from "@/lib/auth/auth";
import { cn } from "@/lib/utils/cn";
import { Logo } from "./logo";

const LINKS = [{ href: "/#features", label: "Features" }, { href: "/#method", label: "How it works" }, { href: "/#evidence", label: "Evidence" }];

/** Floating top bar: logo left, pill links centre, black pill action right (a round menu button on phones). */
export function TopNav() {
  const session = useSession();
  const [open, setOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const cta = session ? { href: "/chat", label: "Open RADA" } : { href: "/signin", label: "Get started" };

  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 8);
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);

  return (
    <header className={cn("fixed inset-x-0 top-0 z-40 transition-[background-color,box-shadow] duration-300", scrolled || open ? "bg-surface/85 shadow-[0_1px_0_var(--border)] backdrop-blur-xl" : "bg-transparent")}>
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-5 sm:px-8">
        <Logo />
        <nav aria-label="Primary" className="hidden items-center gap-1 md:flex">
          {LINKS.map((l) => <Link key={l.href} href={l.href} className="rounded-full px-4 py-2 text-[15px] text-muted transition-colors hover:bg-hover hover:text-fg">{l.label}</Link>)}
        </nav>
        <div className="flex items-center gap-2">
          <Link href={cta.href} className="shine group hidden h-10 items-center gap-2 rounded-full bg-action px-5 text-[15px] font-medium text-action-fg transition-transform hover:scale-[1.04] md:inline-flex">
            {cta.label}<ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
          </Link>
          <button type="button" className="grid size-10 place-items-center rounded-full bg-action text-action-fg md:hidden" aria-label={open ? "Close menu" : "Open menu"} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            {open ? <X className="size-5" aria-hidden /> : <Menu className="size-5" aria-hidden />}
          </button>
        </div>
      </div>
      {open && (
        <nav aria-label="Mobile" className="mx-4 mb-4 flex flex-col gap-1 rounded-3xl border border-border bg-surface p-3 shadow-soft md:hidden">
          {LINKS.map((l) => <Link key={l.href} href={l.href} onClick={() => setOpen(false)} className="rounded-2xl px-4 py-3 text-fg hover:bg-hover">{l.label}</Link>)}
          <Link href={cta.href} onClick={() => setOpen(false)} className="mt-1 inline-flex h-12 items-center justify-center rounded-full bg-action text-action-fg">{cta.label}</Link>
        </nav>
      )}
    </header>
  );
}
