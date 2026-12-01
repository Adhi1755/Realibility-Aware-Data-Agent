"use client";

import { LogOut, Moon, Sun, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import type { Session } from "@/lib/auth/auth";
import { setTheme, useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils/cn";

export function SettingsDialog({
  open, onClose, session, chatCount, onClearChats, onSignOut,
}: { open: boolean; onClose: () => void; session: Session; chatCount: number; onClearChats: () => void; onSignOut: () => void }) {
  const theme = useTheme();
  const [confirm, setConfirm] = useState(false);
  const close = () => { setConfirm(false); onClose(); };

  return (
    <Drawer open={open} onClose={close} title="Settings">
      <div className="space-y-8 text-sm">
        <section aria-labelledby="set-account">
          <h3 id="set-account" className="mb-2 text-xs font-medium text-faint">Account</h3>
          <p className="font-medium text-fg">{session.name}</p>
          <p className="text-muted">{session.email}</p>
          <p className="mt-2 text-xs text-faint">Signed in with a RADA account; datasets and analyses are private to it.</p>
        </section>

        <section aria-labelledby="set-theme">
          <h3 id="set-theme" className="mb-2 text-xs font-medium text-faint">Appearance</h3>
          <div role="radiogroup" aria-label="Theme" className="grid grid-cols-2 gap-2">
            {([["light", "Light", Sun], ["dark", "Dark", Moon]] as const).map(([value, label, Icon]) => (
              <button key={value} type="button" role="radio" aria-checked={theme === value} onClick={() => setTheme(value)}
                className={cn("flex items-center justify-center gap-2 rounded-xl border px-4 py-3 transition-colors", theme === value ? "border-accent bg-accent-soft text-fg" : "border-border-strong text-muted hover:bg-hover")}>
                <Icon className="size-4" aria-hidden />{label}
              </button>
            ))}
          </div>
          <p className="mt-2 text-xs text-faint">The sidebar stays dark in both themes. Animations are switched off automatically if your system asks for reduced motion.</p>
        </section>

        <section aria-labelledby="set-data">
          <h3 id="set-data" className="mb-2 text-xs font-medium text-faint">Your data</h3>
          <p className="text-muted">
            Uploaded files stay on the RADA server. To interpret a question the language model sees the question, column names and types and short category lists — never your rows.
            Statistics are computed and independently verified by RADA, not by the model.
          </p>
          <p className="mt-2 text-xs text-faint">{chatCount} chat{chatCount === 1 ? "" : "s"} saved in this browser.</p>
          {confirm ? (
            <div role="alert" className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-fail/30 bg-fail/[0.06] p-3">
              <span className="text-fail">Remove all {chatCount} chats from this browser? Datasets on the server are not deleted.</span>
              <Button size="sm" variant="danger" onClick={() => { onClearChats(); close(); }}>Yes, clear chats</Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button>
            </div>
          ) : (
            <Button className="mt-3" size="sm" variant="secondary" disabled={chatCount === 0} onClick={() => setConfirm(true)} icon={<Trash2 className="size-3.5" aria-hidden />}>Clear chat history</Button>
          )}
        </section>

        <Button variant="secondary" onClick={onSignOut} icon={<LogOut className="size-4" aria-hidden />}>Sign out</Button>
      </div>
    </Drawer>
  );
}
