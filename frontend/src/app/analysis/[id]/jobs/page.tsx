import type { Metadata } from "next";
import { JobsView } from "@/components/provenance/jobs-view";

export const metadata: Metadata = { title: "Runs & reruns" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <JobsView id={id} />;
}
