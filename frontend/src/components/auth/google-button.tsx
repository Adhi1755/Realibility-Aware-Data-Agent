"use client";

import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api/client";
import { AuthError, signInWithGoogle } from "@/lib/auth/auth";

type GoogleId = {
  initialize: (cfg: { client_id: string; callback: (r: { credential?: string }) => void; ux_mode?: string }) => void;
  renderButton: (el: HTMLElement, opts: Record<string, unknown>) => void;
};
declare global {
  interface Window { google?: { accounts: { id: GoogleId } } }
}

const SRC = "https://accounts.google.com/gsi/client";

function loadGoogle(): Promise<void> {
  if (window.google?.accounts?.id) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>(`script[src="${SRC}"]`);
    const script = existing ?? Object.assign(document.createElement("script"), { src: SRC, async: true, defer: true });
    script.addEventListener("load", () => resolve());
    script.addEventListener("error", () => reject(new Error("Could not load Google sign-in.")));
    if (!existing) document.head.appendChild(script);
  });
}

/**
 * "Continue with Google". Renders only when the backend reports a GOOGLE_CLIENT_ID (GET /auth/config), so a server
 * without Google configured simply shows the email form. Google's own button is used, as its branding rules require.
 */
export function GoogleButton({ onSuccess, onError, disabled }: { onSuccess: () => void; onError: (message: string) => void; disabled?: boolean }) {
  const holder = useRef<HTMLDivElement>(null);
  const [clientId, setClientId] = useState<string | null>(null);
  const handlers = useRef({ onSuccess, onError });
  handlers.current = { onSuccess, onError };

  useEffect(() => {
    let cancelled = false;
    apiFetch<{ google_client_id: string | null }>("/auth/config")
      .then((c) => { if (!cancelled) setClientId(c.google_client_id); })
      .catch(() => { /* backend unreachable: the email form reports that */ });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!clientId || !holder.current) return;
    let cancelled = false;
    loadGoogle()
      .then(() => {
        if (cancelled || !holder.current || !window.google) return;
        window.google.accounts.id.initialize({
          client_id: clientId,
          callback: async ({ credential }) => {
            if (!credential) return handlers.current.onError("Google did not return a sign-in. Try again.");
            try {
              await signInWithGoogle(credential);
              handlers.current.onSuccess();
            } catch (err) {
              handlers.current.onError(err instanceof AuthError ? err.message : "Google sign-in failed. Please try again.");
            }
          },
        });
        window.google.accounts.id.renderButton(holder.current, { type: "standard", theme: "outline", size: "large", shape: "pill", text: "continue_with", logo_alignment: "left", width: 320 });
      })
      .catch((e: Error) => handlers.current.onError(e.message));
    return () => { cancelled = true; };
  }, [clientId]);

  if (!clientId) return null;
  return (
    <div className={disabled ? "pointer-events-none opacity-60" : undefined}>
      <div ref={holder} className="flex justify-center" aria-label="Continue with Google" />
      <div className="my-5 flex items-center gap-3 text-xs text-faint" aria-hidden>
        <span className="h-px flex-1 bg-border" />or<span className="h-px flex-1 bg-border" />
      </div>
    </div>
  );
}
