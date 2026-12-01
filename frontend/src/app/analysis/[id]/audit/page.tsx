import type { Metadata } from "next";
import { AuditView } from "@/components/specification/audit-view";

export const metadata: Metadata = { title: "Audit" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <AuditView id={id} />;
}
