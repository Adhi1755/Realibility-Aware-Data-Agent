"use client";

import { useSyncExternalStore } from "react";
import type { Conversation, Message } from "./types";

const EVENT = "rada-chats-change";
const key = (email: string) => `rada.chats.v1.${email}`;
const EMPTY: Conversation[] = [];

const cache = new Map<string, { raw: string | null; value: Conversation[] }>();

export function readConversations(email: string): Conversation[] {
  const raw = localStorage.getItem(key(email));
  const hit = cache.get(email);
  if (hit && hit.raw === raw) return hit.value;
  let value = EMPTY;
  try {
    value = raw ? (JSON.parse(raw) as Conversation[]) : EMPTY;
  } catch {
    value = EMPTY;
  }
  cache.set(email, { raw, value });
  return value;
}

function write(email: string, list: Conversation[]) {
  try {
    localStorage.setItem(key(email), JSON.stringify(list));
  } catch {
    /* storage full or unavailable: the in-memory view still updates on next read failure-free */
  }
  window.dispatchEvent(new Event(EVENT));
}

const now = () => new Date().toISOString();
export const newId = () => (globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`);

export const chatStore = {
  create(email: string, init: Partial<Conversation> = {}): Conversation {
    const c: Conversation = { id: newId(), title: "New chat", createdAt: now(), updatedAt: now(), messages: [], ...init };
    write(email, [c, ...readConversations(email)]);
    return c;
  },
  update(email: string, id: string, fn: (c: Conversation) => Conversation) {
    write(email, readConversations(email).map((c) => (c.id === id ? { ...fn(c), updatedAt: now() } : c)));
  },
  append(email: string, id: string, ...messages: Message[]) {
    this.update(email, id, (c) => ({ ...c, messages: [...c.messages, ...messages] }));
  },
  rename(email: string, id: string, title: string) {
    this.update(email, id, (c) => ({ ...c, title }));
  },
  togglePin(email: string, id: string) {
    write(email, readConversations(email).map((c) => (c.id === id ? { ...c, pinned: !c.pinned } : c)));
  },
  clear(email: string) {
    write(email, []);
  },
  remove(email: string, id: string) {
    write(email, readConversations(email).filter((c) => c.id !== id));
  },
};

function subscribe(cb: () => void) {
  window.addEventListener(EVENT, cb);
  window.addEventListener("storage", cb);
  return () => {
    window.removeEventListener(EVENT, cb);
    window.removeEventListener("storage", cb);
  };
}

export function useConversations(email: string | undefined): Conversation[] {
  return useSyncExternalStore(
    subscribe,
    () => (email ? readConversations(email) : EMPTY),
    () => EMPTY,
  );
}

export function useConversation(email: string | undefined, id: string | undefined): Conversation | undefined {
  const all = useConversations(email);
  return id ? all.find((c) => c.id === id) : undefined;
}

export const titleFrom = (text: string) => {
  const t = text.replace(/\s+/g, " ").trim();
  return t.length > 56 ? `${t.slice(0, 53)}…` : t;
};
