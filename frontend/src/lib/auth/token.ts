/** Browser-side storage of the access token and the signed-in user. No imports, so the API client can use it without cycles. */

export const TOKEN_KEY = "rada.token.v1";
export const SESSION_KEY = "rada.session.v1";
export const AUTH_EVENT = "rada-auth-change";

export type Session = { email: string; name: string };

const emit = () => window.dispatchEvent(new Event(AUTH_EVENT));

export function getToken(): string | null {
  try {
    return typeof window === "undefined" ? null : localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function saveSession(token: string, session: Session) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(SESSION_KEY, JSON.stringify(session));
  emit();
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(SESSION_KEY);
  emit();
}
