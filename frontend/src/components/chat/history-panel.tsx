"use client";

import { Check, ChevronDown, LogOut, MessageSquare, MoreHorizontal, PanelLeftClose, Pencil, Pin, PinOff, Plus, Search, Settings, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Logo } from "@/components/layout/logo";
import type { Session } from "@/lib/auth/auth";
import { dayGroup, matchesConversation } from "@/lib/chat/search";
import type { Conversation } from "@/lib/chat/types";
import { cn } from "@/lib/utils/cn";
import { ThemeToggle } from "./theme-toggle";

const card = "flex w-full items-center gap-3 rounded-2xl border border-border bg-surface px-4 py-3 text-sm text-muted transition-colors hover:bg-hover hover:text-fg";

type Actions = { onDelete: (id: string) => void; onRename: (id: string, title: string) => void; onPin: (id: string) => void; onNavigate?: () => void };

function ChatRow({ c, active, actions }: { c: Conversation; active: boolean; actions: Actions }) {
  const [menu, setMenu] = useState(false);
  const [rename, setRename] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const box = useRef<HTMLLIElement>(null);

  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) { setMenu(false); setConfirm(false); } };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { setMenu(false); setConfirm(false); } };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [menu]);

  const commit = () => {
    const t = rename?.trim();
    if (t) actions.onRename(c.id, t);
    setRename(null);
  };

  return (
    <li ref={box} className="group relative">
      {rename !== null ? (
        <form onSubmit={(e) => { e.preventDefault(); commit(); }} className="flex items-center gap-1 rounded-2xl border border-accent/60 bg-surface px-3 py-2">
          <input autoFocus value={rename} maxLength={80} aria-label="Chat name" onChange={(e) => setRename(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setRename(null)}
            className="min-w-0 flex-1 bg-transparent text-sm text-fg outline-none" />
          <button type="submit" aria-label="Save name" className="rounded-md p-1 text-ok hover:bg-hover"><Check className="size-4" aria-hidden /></button>
          <button type="button" aria-label="Cancel rename" onClick={() => setRename(null)} className="rounded-md p-1 text-faint hover:bg-hover"><X className="size-4" aria-hidden /></button>
        </form>
      ) : (
        <>
          <Link href={`/chat/${c.id}`} onClick={actions.onNavigate} title={`${c.title} — ${c.dataset?.name ?? "no dataset"}`} aria-current={active ? "page" : undefined}
            className={cn("flex items-center gap-3 rounded-2xl border px-4 py-3 pr-11 text-sm transition-colors",
              active ? "border-border bg-surface text-fg shadow-sm" : "border-transparent text-muted hover:bg-hover hover:text-fg")}>
            {c.pinned ? <Pin className="size-4 shrink-0 text-accent" aria-hidden /> : <MessageSquare className="size-4 shrink-0" aria-hidden />}
            <span className="truncate">{c.title}</span>
          </Link>
          <button type="button" aria-label={`Options for chat: ${c.title}`} aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu((m) => !m)}
            className={cn("absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-faint hover:bg-hover hover:text-fg focus-visible:opacity-100 group-hover:opacity-100", menu ? "opacity-100" : "opacity-0")}>
            <MoreHorizontal className="size-4" aria-hidden />
          </button>
        </>
      )}
      {menu && (
        <div role="menu" className="absolute right-1 top-full z-30 mt-1 w-44 rounded-xl border border-border-strong bg-surface p-1 shadow-soft">
          <button role="menuitem" type="button" onClick={() => { actions.onPin(c.id); setMenu(false); }} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-muted hover:bg-hover hover:text-fg">
            {c.pinned ? <PinOff className="size-4" aria-hidden /> : <Pin className="size-4" aria-hidden />}{c.pinned ? "Unpin" : "Pin to top"}
          </button>
          <button role="menuitem" type="button" onClick={() => { setRename(c.title); setMenu(false); }} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-muted hover:bg-hover hover:text-fg">
            <Pencil className="size-4" aria-hidden />Rename
          </button>
          <button role="menuitem" type="button" onClick={() => (confirm ? actions.onDelete(c.id) : setConfirm(true))} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-fail hover:bg-fail/10">
            <Trash2 className="size-4" aria-hidden />{confirm ? "Click again to delete" : "Delete"}
          </button>
        </div>
      )}
    </li>
  );
}

function Section({ title, count, children, defaultOpen = true }: { title: string; count: number; children: React.ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className="mt-5">
      <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)} className="flex w-full items-center gap-2 px-1 pb-2 text-xs font-medium text-faint hover:text-muted">
        <ChevronDown className={cn("size-4 transition-transform", !open && "-rotate-90")} aria-hidden />{title}<span className="ml-auto tabular rounded-full bg-surface-2 px-2 py-0.5 text-[10px]">{count}</span>
      </button>
      {open && children}
    </section>
  );
}

export function HistoryPanel({
  session, conversations, activeId, onDelete, onRename, onPin, onSignOut, onSettings, onNavigate, onCollapse, startSearching,
}: {
  session: Session; conversations: Conversation[]; activeId?: string; onDelete: (id: string) => void; onRename: (id: string, title: string) => void;
  onPin: (id: string) => void; onSignOut: () => void; onSettings: () => void; onNavigate?: () => void; onCollapse?: () => void; startSearching?: boolean;
}) {
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(!!startSearching);
  const actions: Actions = { onDelete, onRename, onPin, onNavigate };
  const filtered = [...conversations].filter((c) => matchesConversation(c, query)).sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
  const pinned = filtered.filter((c) => c.pinned);
  const rest = filtered.filter((c) => !c.pinned);
  const groups = [...new Set(rest.map((c) => dayGroup(c.updatedAt)))];

  return (
    <div className="sidebar-pane flex h-full flex-col">
      <div className="flex items-center justify-between px-5 pb-3 pt-5">
        <Logo tone="light" />
        {onCollapse && <button type="button" onClick={onCollapse} aria-label="Collapse sidebar" title="Collapse sidebar" className="rounded-lg p-2 text-muted hover:bg-hover hover:text-fg"><PanelLeftClose className="size-5" aria-hidden /></button>}
      </div>

      <div className="space-y-2.5 px-4">
        <Link href="/chat" onClick={onNavigate} className={card}><Plus className="size-4" aria-hidden />New chat</Link>
        {searching ? (
          <div className={cn(card, "py-2.5")}>
            <Search className="size-4 shrink-0" aria-hidden />
            <input autoFocus value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search chats" aria-label="Search chats"
              onKeyDown={(e) => { if (e.key === "Escape") { setQuery(""); setSearching(false); } }} className="min-w-0 flex-1 bg-transparent text-fg outline-none placeholder:text-faint" />
            <button type="button" aria-label="Close search" onClick={() => { setQuery(""); setSearching(false); }} className="rounded-md p-0.5 hover:text-fg"><X className="size-4" aria-hidden /></button>
          </div>
        ) : (
          <button type="button" onClick={() => setSearching(true)} className={card}><Search className="size-4" aria-hidden />Search</button>
        )}
      </div>

      <nav aria-label="Chat history" className="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
        {conversations.length === 0 && <p className="px-2 py-8 text-sm text-faint">Your chats will appear here.</p>}
        {conversations.length > 0 && filtered.length === 0 && <p role="status" className="px-2 py-8 text-sm text-faint">No chats match “{query}”.</p>}
        {pinned.length > 0 && (
          <Section title="Pinned" count={pinned.length}>
            <ul className="space-y-2">{pinned.map((c) => <ChatRow key={c.id} c={c} active={c.id === activeId} actions={actions} />)}</ul>
          </Section>
        )}
        {groups.map((g) => {
          const list = rest.filter((c) => dayGroup(c.updatedAt) === g);
          return (
            <Section key={g} title={g} count={list.length}>
              <ul className="space-y-2">{list.map((c) => <ChatRow key={c.id} c={c} active={c.id === activeId} actions={actions} />)}</ul>
            </Section>
          );
        })}
      </nav>

      <div className="m-4 flex items-center gap-3 rounded-2xl border border-border bg-surface p-3">
        <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-full bg-fg text-sm font-semibold uppercase text-bg">{session.name.slice(0, 1)}</span>
        <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium leading-tight">{session.name}</p><p className="truncate text-xs text-faint">{session.email}</p></div>
        <ThemeToggle />
        <button type="button" onClick={onSettings} aria-label="Settings" title="Settings" className="rounded-lg p-2 text-muted hover:bg-hover hover:text-fg"><Settings className="size-4" aria-hidden /></button>
        <button type="button" onClick={onSignOut} aria-label="Sign out" title="Sign out" className="rounded-lg p-2 text-muted hover:bg-hover hover:text-fg"><LogOut className="size-4" aria-hidden /></button>
      </div>
    </div>
  );
}
