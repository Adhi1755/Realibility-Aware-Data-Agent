"use client";

import { useQueryClient } from "@tanstack/react-query";
import { FileSpreadsheet, PanelLeft, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { AuthGate } from "@/components/auth/auth-gate";
import { Drawer } from "@/components/ui/drawer";
import { signOut, type Session } from "@/lib/auth/auth";
import { analyses, datasets, queries, workflow } from "@/lib/api";
import { ApiError } from "@/lib/api/client";
import { chatStore, newId, titleFrom, useConversation, useConversations } from "@/lib/chat/store";
import type { Conversation, Message } from "@/lib/chat/types";
import { ERROR_COPY } from "@/lib/constants/labels";
import { toRunRequest, type AnalysisOptions } from "@/lib/mutations/start-analysis";
import { qk } from "@/lib/queries/keys";
import { defaultQuestionForm, questionSchema } from "@/lib/schemas/question";
import { readCsvPreview } from "@/lib/utils/csv-preview";
import { QueryAnswer } from "@/components/query/answer-view";
import { AnalysisMessage } from "./analysis-message";
import { Composer, type ComposerHandle, type UploadStatus } from "./composer";
import { FloatField } from "@/components/ui/float-field";
import { ReadinessWorkspace } from "@/components/readiness/readiness-workspace";
import { STATE_LABEL } from "@/components/readiness/labels";
import { useReadiness } from "@/hooks/use-readiness";
import { DatasetPanel } from "./dataset-panel";
import { EmptyState } from "./empty-state";
import { SidebarRail } from "./sidebar-rail";
import { useMediaQuery } from "@/hooks/use-media-query";
import { setSidebarOpen, useSidebarOpen } from "@/lib/chat/ui-state";
import { SettingsDialog } from "./settings-dialog";
import { DatasetMessage } from "./dataset-message";
import { HistoryPanel } from "./history-panel";
import { AssistantRow, prose, ThinkingRow, UserRow } from "./messages";
import { usePinnedScroll } from "./use-pinned-scroll";

const { question: _q, ...DEFAULT_OPTIONS } = defaultQuestionForm;
const at = () => new Date().toISOString();

function describe(err: unknown): string {
  return err instanceof ApiError ? ERROR_COPY[err.code] ?? err.message : "Something went wrong. Please try again.";
}

function Chat({ session, conversationId }: { session: Session; conversationId?: string }) {
  const router = useRouter();
  const qc = useQueryClient();
  const conversations = useConversations(session.email);
  const conv = useConversation(session.email, conversationId);
  const [status, setStatus] = useState<UploadStatus | null>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [options, setOptions] = useState<AnalysisOptions>(DEFAULT_OPTIONS);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [readinessOpen, setReadinessOpen] = useState(false);
  const [searchOnOpen, setSearchOnOpen] = useState(false);
  const sidebarOpen = useSidebarOpen();
  const wide = useMediaQuery("(min-width: 1280px)");
  const readiness = useReadiness(conv?.dataset?.id);
  const justUploaded = !!conv?.dataset && conv.messages.length === 1; // the chat was just created by an upload
  useEffect(() => { if (justUploaded && wide) setPreviewOpen(true); }, [justUploaded, wide]);
  const composerRef = useRef<ComposerHandle>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  usePinnedScroll(scroller, content, `${conv?.id}:${conv?.messages.length}:${busy}`);

  const missing = !!conversationId && !conv && conversations !== undefined;
  const numericColumns = useMemo(() => {
    const profile = conv?.dataset ? qc.getQueryData<{ columns: { name: string; inferred_type: string }[] }>(qk.profile(conv.dataset.id)) : undefined;
    return profile?.columns.filter((c) => c.inferred_type === "numeric").map((c) => c.name) ?? [];
  }, [conv?.dataset, qc, conv?.messages.length]);

  const onFile = async (file: File) => {
    if (conv?.dataset) return;
    setStatus({ kind: "uploading", name: file.name });
    try {
      const ds = await datasets.upload(file);
      setStatus({ kind: "processing", name: file.name });
      await qc.fetchQuery({ queryKey: qk.profile(ds.id), queryFn: () => datasets.profile(ds.id) });
      qc.setQueryData(["dataset", ds.id], ds);
      const sample = await readCsvPreview(file);
      const ref = { id: ds.id, name: ds.original_filename, rows: ds.row_count, columns: ds.column_count };
      const msg: Message = { id: newId(), role: "assistant", kind: "dataset", at: at(), datasetId: ds.id, sample };
      let id = conv?.id;
      if (id) {
        chatStore.update(session.email, id, (c) => ({ ...c, dataset: ref, title: c.title === "New chat" ? ds.original_filename : c.title, messages: [...c.messages, msg] }));
      } else {
        id = chatStore.create(session.email, { title: ds.original_filename, dataset: ref, messages: [msg] }).id;
        router.replace(`/chat/${id}`);
      }
      setStatus(null);
    } catch (err) {
      setStatus({ kind: "error", message: describe(err) });
    }
  };

  const startFullAnalysis = async (datasetId: string, convId: string, question: string) => {
    const a = await analyses.create({ dataset_id: datasetId, question });
    await workflow.run(a.id, toRunRequest(options));
    chatStore.append(session.email, convId, { id: newId(), role: "assistant", kind: "analysis", at: at(), analysisId: a.id, question });
  };

  /** Descriptive questions go to the verified query engine; effect/significance questions to the full reliability workflow. */
  const ask = async (text: string, opts: { forceFull?: boolean; echo?: boolean } = {}): Promise<boolean> => {
    const parsed = questionSchema.shape.question.safeParse(text);
    if (!parsed.success || !conv?.dataset) return false;
    const question = parsed.data;
    if (opts.echo !== false) {
      const user: Message = { id: newId(), role: "user", at: at(), text: question };
      chatStore.update(session.email, conv.id, (c) => ({ ...c, title: c.messages.some((m) => m.role === "user") ? c.title : titleFrom(question), messages: [...c.messages, user] }));
    }
    setBusy(true);
    try {
      const routed = opts.forceFull ? null : await queries.ask(conv.dataset.id, question);
      if (routed === null || routed.route === "inferential") {
        await startFullAnalysis(conv.dataset.id, conv.id, question);
      } else if (routed.execution) {
        // The direct answer first, then any derived analysis (e.g. the "why" comparison), each with its own technical result.
        const parts = [routed.execution, ...(routed.followups ?? [])];
        for (const ex of parts) {
          chatStore.append(session.email, conv.id, { id: newId(), role: "assistant", kind: "query", at: at(), executionId: ex.id, question: ex === routed.execution ? question : ex.question });
          qc.setQueryData(qk.execution(ex.id), ex);
        }
      }
    } catch (err) {
      chatStore.append(session.email, conv.id, { id: newId(), role: "assistant", kind: "text", tone: "error", at: at(), text: `I couldn't answer that. ${describe(err)}` });
    } finally {
      setBusy(false);
    }
    return true;
  };

  const remove = (id: string) => {
    chatStore.remove(session.email, id);
    if (id === conversationId) router.replace("/chat");
  };
  const signOutNow = () => { signOut(); router.replace("/signin"); };
  const lastDatasetId = [...(conv?.messages ?? [])].reverse().find((m) => m.role === "assistant" && m.kind === "dataset")?.id;

  const panel = (onNavigate?: () => void, onCollapse?: () => void) => (
    <HistoryPanel session={session} conversations={conversations} activeId={conv?.id} onDelete={remove} startSearching={searchOnOpen}
      onRename={(id, title) => chatStore.rename(session.email, id, title)} onPin={(id) => chatStore.togglePin(session.email, id)}
      onSignOut={signOutNow} onSettings={() => { setSettingsOpen(true); onNavigate?.(); }} onNavigate={onNavigate} onCollapse={onCollapse} />
  );
  const expand = (search = false) => { setSearchOnOpen(search); setSidebarOpen(true); };

  const firstName = session.name.split(" ")[0] ?? "";
  const hour = new Date().getHours();
  const greeting = `${hour < 5 ? "Working late" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening"}, ${firstName}`;
  const dataset = conv?.dataset;
  const composer = (
    <Composer ref={composerRef} hasDataset={!!dataset} busy={busy} status={status} options={options} onOptions={setOptions} onSend={(t) => ask(t)} onPickFile={onFile} numericColumns={numericColumns}
      dataset={dataset ? { name: dataset.name, rows: dataset.rows, columns: dataset.columns } : undefined} previewOpen={previewOpen} onPreview={() => setPreviewOpen((o) => !o)} />
  );
  const uploading = status?.kind === "uploading" || status?.kind === "processing";
  const showPreview = !!dataset && previewOpen;
  const copyOf = (id: string) => () => (qc.getQueryData(qk.execution(id)) as { record?: { explanation?: { text?: string } } } | undefined)?.record?.explanation?.text || undefined;

  return (
    <div
      className="relative flex h-dvh overflow-hidden bg-bg"
      onDragOver={(e) => { if (e.dataTransfer.types.includes("Files") && !conv?.dataset) { e.preventDefault(); setDragging(true); } }}
      onDragLeave={(e) => { if (e.currentTarget === e.target) setDragging(false); }}
      onDrop={(e) => { e.preventDefault(); setDragging(false); const f = e.dataTransfer.files[0]; if (f && !conv?.dataset) void onFile(f); }}
    >
      {/* Desktop: slim rail by default; the button expands the full chat list (remembered). */}
      <div className="hidden shrink-0 lg:block">
        {sidebarOpen
          ? <aside aria-label="Chat history" className="sidebar-pane h-full w-[18.5rem] border-r border-border">{panel(undefined, () => { setSearchOnOpen(false); setSidebarOpen(false); })}</aside>
          : <SidebarRail session={session} onExpand={() => expand()} onSearch={() => expand(true)} onSettings={() => setSettingsOpen(true)} />}
      </div>
      <Drawer open={historyOpen} onClose={() => setHistoryOpen(false)} title="Chat history" side="left" bare>
        <div className="h-full">{panel(() => setHistoryOpen(false))}</div>
      </Drawer>
      <SettingsDialog open={settingsOpen} onClose={() => setSettingsOpen(false)} session={session} chatCount={conversations.length}
        onClearChats={() => { chatStore.clear(session.email); router.replace("/chat"); }} onSignOut={signOutNow} />

      <div className="app-canvas flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center justify-between gap-3 px-4">
          <div className="flex min-w-0 items-center gap-2">
            <button type="button" onClick={() => setHistoryOpen(true)} aria-label="Open chat history" className="rounded-xl p-2 text-muted hover:bg-hover hover:text-fg lg:hidden"><PanelLeft className="size-5" aria-hidden /></button>
            {conv ? <h1 className="truncate text-sm font-medium text-fg">{conv.title}</h1> : <Link href="/" aria-label="RADA home" className="text-lg font-semibold tracking-tight text-fg">RADA</Link>}
          </div>
          <div className="flex items-center gap-2">
            {dataset && readiness.data && (
              <button type="button" onClick={() => setReadinessOpen(true)} title="Open data readiness"
                className="inline-flex h-9 items-center gap-2 rounded-lg border border-border-strong bg-surface px-3 text-sm text-fg transition-colors hover:bg-hover">
                <span aria-hidden className={`size-2 rounded-full ${readiness.data.readiness.status === "passed" ? "bg-ok" : readiness.data.readiness.status === "blocked" ? "bg-fail" : "bg-warn"}`} />
                <span className="hidden sm:inline">Data readiness:</span> {STATE_LABEL[readiness.data.readiness.status]?.label}
              </button>
            )}
            {dataset && (
              <button type="button" onClick={() => setPreviewOpen((o) => !o)} aria-pressed={previewOpen}
                className="inline-flex h-9 max-w-[14rem] items-center gap-2 rounded-lg border border-border-strong bg-surface px-3 text-sm text-fg transition-colors hover:bg-hover aria-pressed:border-accent aria-pressed:bg-accent-soft">
                <FileSpreadsheet className="size-4 shrink-0 text-accent" aria-hidden /><span className="truncate">{dataset.name}</span>
              </button>
            )}
            <Link href="/chat" aria-label="New chat" title="New chat" className="grid size-9 place-items-center rounded-lg border border-border-strong bg-surface text-fg transition-colors hover:bg-hover lg:hidden"><Plus className="size-4" aria-hidden /></Link>
          </div>
        </header>

        {!conv && !missing ? (
          <div className="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden pb-16">
            <FloatField density={40} />
            <EmptyState greeting={greeting} uploading={uploading} onPickFile={() => composerRef.current?.openFilePicker()}>{composer}</EmptyState>
          </div>
        ) : (
          <>
            <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto">
              <div ref={content} id="main" className="mx-auto w-full max-w-3xl space-y-7 px-4 pb-10 pt-4">
                {missing || !conv ? (
                  <AssistantRow><p className={prose}>That chat isn&apos;t on this device. <Link href="/chat" className="text-accent underline underline-offset-2">Start a new chat</Link>.</p></AssistantRow>
                ) : (
                  <>
                    {conv.messages.map((m) =>
                      m.role === "user" ? <UserRow key={m.id}>{m.text}</UserRow>
                      : m.kind === "text" ? <AssistantRow key={m.id} getCopyText={() => m.text}><p className={m.tone === "error" ? `${prose} text-fail` : prose} role={m.tone === "error" ? "alert" : undefined}>{m.text}</p></AssistantRow>
                      : m.kind === "dataset" ? <DatasetMessage key={m.id} message={m} canAsk={!busy && m.id === lastDatasetId} onAsk={(q) => void ask(q)} onPreview={() => setPreviewOpen(true)} onReview={() => setReadinessOpen(true)} />
                      : m.kind === "query" ? <AssistantRow key={m.id} getCopyText={copyOf(m.executionId)} onRetry={busy ? undefined : () => void ask(m.question)}><QueryAnswer executionId={m.executionId} onEscalate={(q) => void ask(q, { forceFull: true, echo: false })} /></AssistantRow>
                      : <AssistantRow key={m.id} onRetry={busy ? undefined : () => void ask(m.question, { forceFull: true })}><AnalysisMessage analysisId={m.analysisId} onOpenReadiness={() => setReadinessOpen(true)} /></AssistantRow>,
                    )}
                    {busy && <ThinkingRow />}
                  </>
                )}
              </div>
            </div>
            {!missing && (
              <div className="shrink-0 bg-gradient-to-t from-bg via-bg/90 to-transparent pb-3 pt-2">
                {composer}
                <p className="mt-2 text-center text-xs text-faint">RADA can make mistakes. Check the evidence behind important answers.</p>
              </div>
            )}
          </>
        )}
      </div>

      {/* Dataset preview: docked panel on wide screens, overlay drawer below that. */}
      {showPreview && wide && (
        <aside aria-label="Dataset preview" className="hidden h-full w-[30rem] shrink-0 border-l border-border xl:block"><DatasetPanel datasetId={dataset.id} onClose={() => setPreviewOpen(false)} /></aside>
      )}
      <Drawer open={showPreview && !wide} onClose={() => setPreviewOpen(false)} title="Dataset preview" bare>
        {dataset && <div className="h-full"><DatasetPanel datasetId={dataset.id} onClose={() => setPreviewOpen(false)} /></div>}
      </Drawer>

      {dataset && <ReadinessWorkspace datasetId={dataset.id} open={readinessOpen} onClose={() => setReadinessOpen(false)} onContinue={() => composerRef.current?.focus()} />}

      {dragging && (
        <div className="pointer-events-none absolute inset-3 z-50 grid place-items-center rounded-3xl border-2 border-dashed border-accent bg-bg/85 backdrop-blur" role="status">
          <p className="text-2xl font-medium text-accent">Drop your dataset to start</p>
        </div>
      )}
    </div>
  );
}

export function ChatApp({ conversationId }: { conversationId?: string }) {
  return <AuthGate>{(session) => <Chat key={conversationId ?? "new"} session={session} conversationId={conversationId} />}</AuthGate>;
}

export type { Conversation };
