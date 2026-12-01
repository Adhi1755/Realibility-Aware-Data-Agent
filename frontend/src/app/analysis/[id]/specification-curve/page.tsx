import type { Metadata } from "next";
import { CurveView } from "@/components/specification/curve-view";

export const metadata: Metadata = { title: "Specification curve" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <CurveView id={id} />;
}
