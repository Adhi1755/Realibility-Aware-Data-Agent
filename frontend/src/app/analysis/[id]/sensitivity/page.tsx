import type { Metadata } from "next";
import { SensitivityView } from "@/components/sensitivity/sensitivity-view";

export const metadata: Metadata = { title: "Sensitivity" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <SensitivityView id={id} />;
}
