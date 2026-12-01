import type { CsvPreview } from "@/lib/utils/csv-preview";

export type DatasetRef = { id: string; name: string; rows: number; columns: number };

type Base = { id: string; at: string };
export type UserMessage = Base & { role: "user"; text: string };
export type AssistantText = Base & { role: "assistant"; kind: "text"; text: string; tone?: "error" };
export type DatasetMessage = Base & { role: "assistant"; kind: "dataset"; datasetId: string; sample: CsvPreview | null };
export type AnalysisMessage = Base & { role: "assistant"; kind: "analysis"; analysisId: string; question: string };
/** A verified query answer; the execution record (the evidence) lives on the backend and is fetched by id. */
export type QueryMessage = Base & { role: "assistant"; kind: "query"; executionId: string; question: string };
export type Message = UserMessage | AssistantText | DatasetMessage | AnalysisMessage | QueryMessage;

/**
 * Only references are stored. Results, progress and reports are always read from the backend by id, so the
 * chat never holds a copy of anything the backend is the source of truth for.
 */
export type Conversation = {
  id: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  dataset?: DatasetRef;
  pinned?: boolean;
  messages: Message[];
};
