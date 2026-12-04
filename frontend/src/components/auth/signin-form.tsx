"use client";

import { ArrowLeft, ArrowRight, Eye, EyeOff, Lock, Mail, ShieldCheck, User } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { GoogleButton } from "@/components/auth/google-button";
import { Logo } from "@/components/layout/logo";
import { FloatField } from "@/components/ui/float-field";
import { useMotion } from "@/hooks/use-gsap";
import { AuthError, signIn, signUp, useSession } from "@/lib/auth/auth";
import { gsap } from "@/lib/gsap";
import { cn } from "@/lib/utils/cn";

function Field({ id, label, icon, children }: { id: string; label: string; icon: ReactNode; children: ReactNode }) {
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-[13px] font-medium text-fg">{label}</label>
      <div className="group relative">
        <span className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-faint transition-colors group-focus-within:text-fg">{icon}</span>
        {children}
      </div>
    </div>
  );
}
const input = "h-12 w-full rounded-2xl border border-border bg-surface-2/70 pl-11 pr-4 text-[15px] text-fg outline-none transition-[border-color,background-color] placeholder:text-faint hover:border-border-strong focus:border-fg focus:bg-surface";

/** Compact floating card (not a full-screen layout) with a sliding sign-in / sign-up switch. */
export function SignInForm() {
  const router = useRouter();
  const session = useSession();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [show, setShow] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useMotion(root, (el) => {
    gsap.fromTo(el.querySelector("[data-card]"), { y: 28, opacity: 0, scale: 0.98 }, { y: 0, opacity: 1, scale: 1, duration: 0.8, ease: "power3.out" });
    gsap.fromTo(el.querySelectorAll("[data-fade]"), { y: 10, opacity: 0 }, { y: 0, opacity: 1, duration: 0.5, ease: "power2.out", stagger: 0.06, delay: 0.25 });
  });

  useEffect(() => { if (session) router.replace("/chat"); }, [session, router]);

  const switchTo = (m: "signin" | "signup") => { setMode(m); setError(null); };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (mode === "signup") await signUp(form.name, form.email, form.password);
      else await signIn(form.email, form.password);
      router.replace("/chat");
    } catch (err) {
      setError(err instanceof AuthError ? err.message : "Something went wrong. Please try again.");
      setBusy(false);
    }
  };

  const signin = mode === "signin";
  return (
    <div ref={root} className="relative flex min-h-dvh flex-col overflow-hidden bg-surface text-fg">
      <FloatField density={55} />
      <div className="orb -right-24 -top-24 size-[26rem]" aria-hidden />
      <header className="relative z-10 flex items-center justify-between px-5 py-4 sm:px-8">
        <Link href="/" className="group inline-flex h-10 items-center gap-2 rounded-full border border-border-strong bg-surface/80 pl-3 pr-4 text-sm font-medium text-fg backdrop-blur transition-colors hover:bg-hover">
          <ArrowLeft className="size-4 transition-transform group-hover:-translate-x-0.5" aria-hidden />Back to home
        </Link>
        <Logo />
      </header>

      <main id="main" className="relative z-10 flex flex-1 items-center justify-center px-5 pb-10">
        <div data-card className="spin-border w-full max-w-[26rem] shadow-[0_30px_90px_rgb(109_40_217/0.14)]">
          <div className="rounded-[1.75rem] bg-surface/90 p-7 backdrop-blur-xl sm:p-8">
            <div role="tablist" aria-label="Account" className="relative grid grid-cols-2 rounded-full bg-surface-2 p-1" data-fade>
              <span aria-hidden className={cn("absolute inset-y-1 left-1 w-[calc(50%-4px)] rounded-full bg-surface shadow-sm transition-transform duration-300 ease-out", !signin && "translate-x-full")} />
              {(["signin", "signup"] as const).map((m) => (
                <button key={m} type="button" role="tab" aria-selected={mode === m} onClick={() => switchTo(m)}
                  className={cn("relative z-10 h-10 rounded-full text-sm font-medium transition-colors", mode === m ? "text-fg" : "text-muted hover:text-fg")}>{m === "signin" ? "Sign in" : "Sign up"}</button>
              ))}
            </div>

            <h1 data-fade className="display mt-7 text-[1.9rem]">{signin ? "Welcome back" : "Create your account"}</h1>
            <p data-fade className="mt-1.5 text-sm text-muted">{signin ? "Sign in to continue to your analyses." : "Start analyzing your data in under a minute."}</p>

            <div data-fade className="mt-6">
              <GoogleButton disabled={busy} onSuccess={() => router.replace("/chat")} onError={setError} />
            </div>

            <form onSubmit={submit} className="space-y-4" noValidate>
              {!signin && (
                <div data-fade><Field id="name" label="Name" icon={<User className="size-[18px]" aria-hidden />}>
                  <input id="name" autoComplete="name" className={input} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Ada Lovelace" />
                </Field></div>
              )}
              <div data-fade><Field id="email" label="Email" icon={<Mail className="size-[18px]" aria-hidden />}>
                <input id="email" type="email" autoComplete="email" required className={input} value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} placeholder="you@example.com" />
              </Field></div>
              <div data-fade><Field id="password" label="Password" icon={<Lock className="size-[18px]" aria-hidden />}>
                <input id="password" type={show ? "text" : "password"} autoComplete={signin ? "current-password" : "new-password"} required className={`${input} pr-12`} value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })} placeholder={signin ? "Your password" : "At least 8 characters"} />
                <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"} aria-pressed={show}
                  className="absolute right-3 top-1/2 -translate-y-1/2 rounded-md p-1.5 text-faint hover:bg-hover hover:text-fg">
                  {show ? <EyeOff className="size-[18px]" aria-hidden /> : <Eye className="size-[18px]" aria-hidden />}
                </button>
              </Field></div>
              {error && <p role="alert" className="rounded-2xl border border-fail/30 bg-fail/[0.06] px-3.5 py-2.5 text-sm text-fail">{error}</p>}
              <button data-fade type="submit" disabled={busy} aria-busy={busy}
                className="shine group inline-flex h-12 w-full items-center justify-center gap-2 rounded-full bg-action text-[15px] font-medium text-action-fg transition-[transform,opacity] hover:scale-[1.02] disabled:opacity-60 disabled:hover:scale-100">
                {busy && <span className="size-4 animate-spin rounded-full border-2 border-current border-t-transparent" aria-hidden />}
                {signin ? "Sign in" : "Create account"}{!busy && <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />}
              </button>
            </form>

            <p data-fade className="mt-5 flex items-start gap-2 text-xs leading-relaxed text-faint">
              <ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden />
              <span>Accounts are stored by the RADA backend; your datasets are visible only to your account.</span>
            </p>
          </div>
        </div>
      </main>
    </div>
  );
}
