import type { Conversation } from "./types";

/** Case-insensitive match on title, dataset name and the text of the user's questions. */
export function matchesConversation(c: Conversation, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  if (c.title.toLowerCase().includes(q) || c.dataset?.name.toLowerCase().includes(q)) return true;
  return c.messages.some((m) => m.role === "user" && m.text.toLowerCase().includes(q));
}

export function dayGroup(updatedAt: string, now = Date.now()): "Today" | "Yesterday" | "Previous 7 days" | "Older" {
  const days = Math.floor((now - new Date(updatedAt).getTime()) / 86_400_000);
  return days < 1 ? "Today" : days < 2 ? "Yesterday" : days < 8 ? "Previous 7 days" : "Older";
}
