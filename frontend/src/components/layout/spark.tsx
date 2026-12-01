import { cn } from "@/lib/utils/cn";

const DOTS = [0, 60, 120, 180, 240, 300];

/** RADA's mark: six data points orbiting an empty centre (the "verified" gap). Doubles as the spinner. */
export function Spark({ className, spinning }: { className?: string; spinning?: boolean }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden className={cn("size-5 text-fg", spinning && "spark-spin", className)} fill="currentColor">
      {DOTS.map((deg, i) => {
        const r = (deg * Math.PI) / 180;
        return <circle key={deg} cx={+(12 + 7.4 * Math.cos(r)).toFixed(2)} cy={+(12 + 7.4 * Math.sin(r)).toFixed(2)} r={i % 2 ? 2.5 : 3.1} />;
      })}
    </svg>
  );
}
