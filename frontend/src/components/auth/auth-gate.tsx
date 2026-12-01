"use client";

import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { useSession, type Session } from "@/lib/auth/auth";

/** Renders children only for a signed-in user; otherwise sends the visitor to /signin. */
/**
 * `children` may be plain nodes (usable from Server Components, which cannot pass functions to Client Components)
 * or a render function that receives the signed-in session (usable from other Client Components).
 */
export function AuthGate({ children }: { children: ReactNode | ((session: Session) => ReactNode) }) {
  const session = useSession();
  const router = useRouter();
  useEffect(() => {
    if (session === null) router.replace("/signin");
  }, [session, router]);

  if (!session) {
    return (
      <div className="grid min-h-dvh place-items-center" role="status" aria-live="polite">
        <span className="size-6 animate-spin rounded-full border-2 border-accent border-t-transparent" aria-hidden />
        <span className="sr-only">Checking your session…</span>
      </div>
    );
  }
  return <>{typeof children === "function" ? children(session) : children}</>;
}
