"use client";

import { MessageSquare, PanelLeftOpen, Plus, Search, Settings } from "lucide-react";
import Link from "next/link";
import { Spark } from "@/components/layout/spark";
import type { Session } from "@/lib/auth/auth";

const btn = "grid size-10 place-items-center rounded-xl text-muted transition-colors hover:bg-hover hover:text-fg";

/** Slim always-visible rail; every button either navigates or expands the full history panel. */
export function SidebarRail({ session, onExpand, onSearch, onSettings }: { session: Session; onExpand: () => void; onSearch: () => void; onSettings: () => void }) {
  return (
    <nav aria-label="Quick navigation" className="sidebar-pane flex h-full w-[3.75rem] flex-col items-center gap-1 border-r border-border py-3">
      <button type="button" onClick={onExpand} aria-label="Open sidebar" title="Open sidebar" className={`${btn} mb-2`}><PanelLeftOpen className="size-5" aria-hidden /></button>
      <Link href="/chat" aria-label="New chat" title="New chat" className="grid size-10 place-items-center rounded-full bg-action text-action-fg transition-transform hover:scale-105"><Plus className="size-5" aria-hidden /></Link>
      <button type="button" onClick={onSearch} aria-label="Search chats" title="Search chats" className={`${btn} mt-2`}><Search className="size-5" aria-hidden /></button>
      <button type="button" onClick={onExpand} aria-label="Chat history" title="Chat history" className={btn}><MessageSquare className="size-5" aria-hidden /></button>
      <div className="mt-auto flex flex-col items-center gap-2">
        <button type="button" onClick={onSettings} aria-label="Settings" title="Settings" className={btn}><Settings className="size-5" aria-hidden /></button>
        <button type="button" onClick={onSettings} aria-label={`Account: ${session.name}`} title={session.name}
          className="grid size-9 place-items-center rounded-full bg-fg text-sm font-semibold uppercase text-bg">{session.name.slice(0, 1)}</button>
        <Spark className="mb-1 size-5 text-faint" />
      </div>
    </nav>
  );
}
