"use client";

import {
  Activity, ArrowLeft, BarChart3, FileText, GitBranch, History, Layers, Menu, MessageSquare, Plus, ShieldCheck, X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { ButtonLink } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useAnalysisStatus } from "@/hooks/use-analysis-status";
import { cn } from "@/lib/utils/cn";
import { Logo } from "./logo";

const NAV = [
  { slug: "", label: "Overview", icon: Activity },
  { slug: "report", label: "Report", icon: FileText },
  { slug: "sensitivity", label: "Sensitivity", icon: BarChart3 },
  { slug: "specification-curve", label: "Curve", icon: Layers },
  { slug: "audit", label: "Audit", icon: ShieldCheck },
  { slug: "provenance", label: "Provenance", icon: GitBranch },
  { slug: "jobs", label: "Runs & reruns", icon: History },
];

function NavList({ id, onNavigate }: { id: string; onNavigate?: () => void }) {
  const pathname = usePathname();
  const { data } = useAnalysisStatus(id);
  const base = `/analysis/${id}`;
  return (
    <nav aria-label="Analysis" className="flex flex-col gap-0.5">
      {NAV.map(({ slug, label, icon: Icon }) => {
        const href = slug ? `${base}/${slug}` : base;
        const active = slug ? pathname.startsWith(href) : pathname === base;
        const needsReport = slug && ["report", "sensitivity", "specification-curve", "audit"].includes(slug);
        const disabled = needsReport && data && !data.report_available;
        return (
          <Link key={label} href={href} onClick={onNavigate} aria-current={active ? "page" : undefined}
            aria-disabled={disabled || undefined}
            className={cn(
              "flex items-center gap-2.5 rounded-2xl border border-transparent px-3 py-2.5 text-sm text-muted transition-colors hover:bg-hover hover:text-fg",
              active && "border-border bg-surface text-fg shadow-sm",
              disabled && "opacity-50",
            )}>
            <Icon className="size-4" aria-hidden />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}

/** Returns to wherever the user came from (usually their chat); falls back to the chat home on a direct visit. */
function BackBar({ id }: { id: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const section = NAV.find((n) => n.slug && pathname.startsWith(`/analysis/${id}/${n.slug}`))?.label ?? "Overview";
  const goBack = () => { if (window.history.length > 1) router.back(); else router.push("/chat"); };
  return (
    <div className="mb-8 flex flex-wrap items-center gap-3">
      <button type="button" onClick={goBack} className="inline-flex h-10 items-center gap-2 rounded-full border border-border-strong bg-surface px-4 text-sm font-medium text-fg shadow-sm transition-colors hover:bg-hover">
        <ArrowLeft className="size-4" aria-hidden />Back to chat
      </button>
      <nav aria-label="Breadcrumb" className="text-sm text-faint">
        <Link href="/chat" className="hover:text-fg">Chat</Link><span className="mx-2">/</span>Analysis<span className="mx-2">/</span><span className="text-fg">{section}</span>
      </nav>
    </div>
  );
}

export function AnalysisShell({ id, children }: { id: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const { data } = useAnalysisStatus(id);
  return (
    <div className="app-canvas flex h-dvh flex-col overflow-hidden lg:grid lg:grid-cols-[248px_1fr]">
      {/* desktop sidebar */}
      <aside className="sidebar-pane hidden h-dvh flex-col justify-between border-r border-border px-3 py-5 lg:flex">
        <div className="space-y-6">
          <div className="px-3"><Logo tone="light" /></div>
          <NavList id={id} />
        </div>
        <div className="space-y-1">
          {data && <div className="px-3 pb-3"><Badge tone={data.workflow_state === "completed" ? "ok" : data.workflow_state === "failed" ? "fail" : "neutral"}>{data.workflow_state.replace(/_/g, " ")}</Badge></div>}
          <Link href="/chat" className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-muted hover:bg-hover hover:text-fg"><MessageSquare className="size-4" aria-hidden /> Back to chat</Link>
          <ButtonLink href="/chat" className="w-full rounded-full !bg-action !text-action-fg"><Plus className="size-4" aria-hidden /> New chat</ButtonLink>
        </div>
      </aside>

      {/* mobile / tablet top bar */}
      <header className="z-40 shrink-0 border-b border-border bg-bg/85 backdrop-blur-md lg:hidden">
        <div className="flex h-14 items-center justify-between px-4">
          <Logo />
          <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label={open ? "Close menu" : "Open menu"} className="rounded-md p-2 text-muted hover:text-fg">
            {open ? <X className="size-5" aria-hidden /> : <Menu className="size-5" aria-hidden />}
          </button>
        </div>
        {open && (
          <div className="space-y-3 border-t border-border px-3 py-3">
            <NavList id={id} onNavigate={() => setOpen(false)} />
            <ButtonLink href="/chat" className="w-full"><Plus className="size-4" aria-hidden /> Back to chat</ButtonLink>
          </div>
        )}
      </header>

      <main className="min-h-0 min-w-0 flex-1 overflow-y-auto px-4 py-8 sm:px-8 lg:h-dvh lg:px-12 lg:py-12">
        <div className="mx-auto max-w-5xl"><BackBar id={id} />{children}</div>
      </main>
    </div>
  );
}
