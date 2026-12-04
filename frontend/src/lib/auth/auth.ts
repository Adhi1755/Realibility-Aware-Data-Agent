/**
 * Authentication against the RADA backend (`/api/v1/auth/*`). The backend owns the accounts: passwords are salted scrypt
 * hashes on the server, sign-in returns a signed bearer token, and every data route only serves the signed-in account's data.
 * The token and the display name live in this browser's localStorage; the token is sent by `apiFetch` on every request.
 */
import { useSyncExternalStore } from "react";
import { ApiError, apiFetch } from "@/lib/api/client";
import { AUTH_EVENT, SESSION_KEY, clearSession, saveSession, type Session } from "@/lib/auth/token";

export type { Session };

export class AuthError extends Error {}

type TokenResponse = { access_token: string; user: { email: string; name: string } };

async function authenticate(path: "/auth/login" | "/auth/register" | "/auth/google", body: Record<string, string>): Promise<Session> {
  try {
    const out = await apiFetch<TokenResponse>(path, { method: "POST", body });
    const session: Session = { email: out.user.email, name: out.user.name };
    saveSession(out.access_token, session);
    return session;
  } catch (err) {
    if (err instanceof ApiError) {
      if (err.status === 0) throw new AuthError("Cannot reach the RADA backend. Is it running?");
      if (err.status === 422) throw new AuthError("Check your email address and use a password of at least 8 characters.");
      throw new AuthError(err.message);
    }
    throw err;
  }
}

export const signUp = (name: string, email: string, password: string) =>
  authenticate("/auth/register", { name: name.trim(), email: email.trim(), password });

export const signIn = (email: string, password: string) => authenticate("/auth/login", { email: email.trim(), password });

/** `credential` is the ID token Google Identity Services hands to the page; the backend verifies it with Google. */
export const signInWithGoogle = (credential: string) => authenticate("/auth/google", { credential });

export function signOut() {
  clearSession();
}

// --- reactive session (undefined = not yet read on the client, null = signed out)
let cachedRaw: string | null | undefined;
let cachedSession: Session | null = null;

function snapshot(): Session | null {
  const raw = localStorage.getItem(SESSION_KEY);
  if (raw !== cachedRaw) {
    cachedRaw = raw;
    try {
      cachedSession = raw ? (JSON.parse(raw) as Session) : null;
    } catch {
      cachedSession = null;
    }
  }
  return cachedSession;
}

function subscribe(cb: () => void) {
  window.addEventListener(AUTH_EVENT, cb);
  window.addEventListener("storage", cb);
  return () => {
    window.removeEventListener(AUTH_EVENT, cb);
    window.removeEventListener("storage", cb);
  };
}

/** `undefined` while hydrating, `null` when signed out. */
export function useSession(): Session | null | undefined {
  return useSyncExternalStore(subscribe, snapshot, () => undefined);
}
