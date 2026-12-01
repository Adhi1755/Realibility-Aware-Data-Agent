import type { Metadata } from "next";
import { WorkflowView } from "@/components/analysis/workflow-view";

export const metadata: Metadata = { title: "Analysis" };

export default async function AnalysisPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <WorkflowView id={id} />;
}
