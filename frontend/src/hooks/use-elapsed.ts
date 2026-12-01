"use client";

import { useEffect, useRef, useState } from "react";

/** "m:ss" since `startIso`, ticking every second while `active`. */
export function useElapsed(startIso: string | null | undefined, active: boolean): string {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [active]);
  if (!startIso) return "0:00";
  const secs = Math.max(0, Math.floor((now - new Date(startIso).getTime()) / 1000));
  return `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;
}

/** True when `key` has not changed for `ms` while `active` (e.g. the backend is waiting on a rate-limited API). */
export function useStalled(key: string, active: boolean, ms = 25_000): boolean {
  const last = useRef({ key, at: Date.now() });
  const [stalled, setStalled] = useState(false);

  useEffect(() => {
    if (last.current.key !== key) {
      last.current = { key, at: Date.now() };
      setStalled(false);
    }
  }, [key]);

  useEffect(() => {
    if (!active) {
      setStalled(false);
      return;
    }
    const t = setInterval(() => setStalled(Date.now() - last.current.at > ms), 2000);
    return () => clearInterval(t);
  }, [active, ms]);

  return stalled;
}
