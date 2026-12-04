import { Home, MessageSquare, Plus, Search, ShieldCheck } from "lucide-react";
import { Spark } from "@/components/layout/spark";

const BARS = [{ l: "Search", v: 900 }, { l: "Email", v: 500 }, { l: "Social", v: 350 }];
const NAV = [{ Icon: Plus, label: "New chat" }, { Icon: Search, label: "Search" }, { Icon: Home, label: "Home" }];

/** A static picture of the product for the landing page. The numbers are a labelled illustration, not analysis output. */
export function AppPreview() {
  return (
    <figure className="mx-auto w-full max-w-5xl" aria-label="Illustration of the RADA chat workspace">
      <div className="glow-frame p-3 sm:p-4">
        <div className="overflow-hidden rounded-3xl border border-border bg-surface shadow-soft">
          <div className="flex items-center gap-2 border-b border-border bg-surface-2 px-4 py-3">
            <span className="size-3 rounded-full bg-[#ff5f57]" /><span className="size-3 rounded-full bg-[#febc2e]" /><span className="size-3 rounded-full bg-[#28c840]" />
            <span className="mx-auto rounded-md bg-surface px-10 py-1 text-[11px] text-faint">rada.app/chat</span>
          </div>
          <div className="grid min-h-[22rem] grid-cols-[13rem_1fr] max-sm:grid-cols-1">
            <div className="space-y-2 border-r border-border bg-surface-2 p-4 max-sm:hidden" aria-hidden>
              <div className="mb-4 flex items-center gap-2"><Spark className="size-5" /><span className="font-medium text-fg">RADA</span></div>
              {NAV.map(({ Icon, label }) => <div key={label} className="flex items-center gap-2 rounded-xl bg-surface px-3 py-2 text-xs text-muted shadow-sm"><Icon className="size-3.5" />{label}</div>)}
              <p className="px-1 pt-3 text-[10px] text-faint">Today</p>
              {["Revenue by channel", "Missing values check"].map((t) => <div key={t} className="flex items-center gap-2 rounded-xl px-3 py-2 text-xs text-muted"><MessageSquare className="size-3.5" />{t}</div>)}
            </div>
            <div className="space-y-4 p-6 text-left">
              <div className="ml-auto w-fit rounded-3xl bg-user px-4 py-2 text-sm text-fg">Which channel generated the highest revenue?</div>
              <div className="space-y-3">
                <span className="inline-flex items-center gap-1.5 rounded-md bg-ok/12 px-2 py-0.5 text-xs font-medium text-ok"><ShieldCheck className="size-3.5" />Verified</span>
                <p className="text-[15px] text-fg">Search had the highest total revenue: 900. The lowest was Social (350).</p>
                <div className="rounded-2xl border border-border bg-surface p-4">
                  <ul className="space-y-2">
                    {BARS.map((b) => (
                      <li key={b.l} className="grid grid-cols-[4rem_1fr_2.5rem] items-center gap-3 text-xs text-muted">
                        <span>{b.l}</span><span className="h-3 rounded-full bg-surface-2"><span className="block h-full rounded-full bg-fg" style={{ width: `${(b.v / 900) * 100}%` }} /></span><span className="tabular text-fg">{b.v}</span>
                      </li>
                    ))}
                  </ul>
                </div>
                <p className="text-xs text-muted">12 / 12 checks passed · open the evidence trail</p>
              </div>
            </div>
          </div>
        </div>
      </div>
      <figcaption className="mt-5 text-center text-xs text-faint">Illustrative example with made-up numbers.</figcaption>
    </figure>
  );
}
