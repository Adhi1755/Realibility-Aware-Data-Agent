"use client";

import { useSyncExternalStore } from "react";

const KEY = "rada.sidebar.v1";
const EVENT = "rada-sidebar-change";

/** Sidebar is collapsed to an icon rail by default (like Claude) and the choice is remembered. */
export function setSidebarOpen(open: boolean) {
  try { localStorage.setItem(KEY, open ? "1" : "0"); } catch { /* private mode: applies for this session only */ }
  window.dispatchEvent(new Event(EVENT));
}

export function useSidebarOpen(): boolean {
  return useSyncExternalStore(
    (cb) => { window.addEventListener(EVENT, cb); return () => window.removeEventListener(EVENT, cb); },
    () => { try { return localStorage.getItem(KEY) === "1"; } catch { return false; } },
    () => false,
  );
}
