import type { Metadata } from "next";
import { ProvenanceView } from "@/components/provenance/provenance-view";

export const metadata: Metadata = { title: "Provenance" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ProvenanceView id={id} />;
}
