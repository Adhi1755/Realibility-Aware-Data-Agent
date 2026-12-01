import type { ReactNode } from "react";
import { Logo } from "@/components/layout/logo";
import { ScrollProgress } from "@/components/ui/scroll-progress";
import { TopNav } from "@/components/layout/top-nav";

/** The marketing site uses the white-and-blue palette. */
export default function SiteLayout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh bg-bg text-fg">
      <ScrollProgress />
      <TopNav />
      <main id="main">{children}</main>
      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-col gap-4 px-5 py-10 text-xs text-faint sm:flex-row sm:items-center sm:justify-between">
          <Logo />
          <p>RADA — Reliability-Aware Data Agent. The reliability score is a prototype metric and is not scientifically validated.</p>
        </div>
      </footer>
    </div>
  );
}
