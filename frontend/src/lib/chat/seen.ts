const KEY = "rada.narrated.v1";
const MAX = 500;

function read(): string[] {
  try { return JSON.parse(localStorage.getItem(KEY) ?? "[]") as string[]; } catch { return []; }
}

/** Answers whose narration already played are not replayed on reload or when a chat is reopened. */
export const narration = {
  seen: (id: string) => read().includes(id),
  mark: (id: string) => {
    try { localStorage.setItem(KEY, JSON.stringify([...read().filter((x) => x !== id), id].slice(-MAX))); } catch { /* storage unavailable: it may replay once */ }
  },
};

/** Narrate only answers that were produced moments ago (older ones are history, not live replies). */
export const isFresh = (createdAt: string | undefined, maxAgeMs = 3 * 60_000) => {
  const t = createdAt ? Date.parse(createdAt) : NaN;
  return Number.isFinite(t) && Date.now() - t < maxAgeMs;
};
