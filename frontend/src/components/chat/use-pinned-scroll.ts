"use client";

import { useEffect, useRef, type RefObject } from "react";

/** Keeps a scroll container pinned to the bottom while content grows, unless the user scrolled up. */
export function usePinnedScroll(container: RefObject<HTMLElement | null>, content: RefObject<HTMLElement | null>, trigger: unknown) {
  const pinned = useRef(true);

  useEffect(() => {
    const el = container.current;
    if (!el) return;
    const onScroll = () => { pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 96; };
    el.addEventListener("scroll", onScroll, { passive: true });
    return () => el.removeEventListener("scroll", onScroll);
  }, [container]);

  useEffect(() => {
    const el = container.current, inner = content.current;
    if (!el || !inner) return;
    const ro = new ResizeObserver(() => { if (pinned.current) el.scrollTo({ top: el.scrollHeight }); });
    ro.observe(inner);
    return () => ro.disconnect();
  }, [container, content]);

  useEffect(() => {
    pinned.current = true; // a new message always brings the view to the bottom
    container.current?.scrollTo({ top: container.current.scrollHeight, behavior: "smooth" });
  }, [trigger, container]);
}
