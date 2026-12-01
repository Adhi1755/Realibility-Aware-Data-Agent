import Link from "next/link";
import { cn } from "@/lib/utils/cn";
import { Spark } from "./spark";

export function Logo({ href = "/", className }: { href?: string; className?: string; tone?: "auto" | "light" }) {
  return (
    <Link href={href} className={cn("inline-flex items-center gap-2", className)} aria-label="RADA home">
      <Spark className="size-[26px]" />
      <span className="text-[21px] font-medium leading-none tracking-tight text-fg">RADA</span>
    </Link>
  );
}
