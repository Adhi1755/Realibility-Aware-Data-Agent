"use client";

import { RotateCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { describeError } from "@/components/ui/state";
import { isActive, useAnalysisStatus, useRerunAnalysis } from "@/hooks/use-analysis-status";

export function RerunButton({ id, variant = "secondary", navigate = true }: { id: string; variant?: "secondary" | "ghost"; navigate?: boolean }) {
  const router = useRouter();
  const status = useAnalysisStatus(id);
  const rerun = useRerunAnalysis(id);
  return (
    <div>
      <Button variant={variant} loading={rerun.isPending} disabled={isActive(status.data)} icon={<RotateCw className="size-4" aria-hidden />}
        onClick={() => rerun.mutate({}, { onSuccess: () => { if (navigate) router.push(`/analysis/${id}`); } })}>
        Re-run analysis
      </Button>
      {rerun.isError && <p role="alert" className="mt-2 text-xs text-fail">{describeError(rerun.error).body}</p>}
    </div>
  );
}
