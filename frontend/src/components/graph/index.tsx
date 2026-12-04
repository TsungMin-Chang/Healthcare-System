"use client";
import dynamic from "next/dynamic";
import { NODE_COLORS } from "./colors";

// Browser-only import: the graph library draws on a <canvas> and needs `window`.
export const GraphView = dynamic(() => import("./graph-canvas"), {
  ssr: false,
  loading: () => <div className="flex h-[460px] items-center justify-center rounded-lg border text-sm text-muted-foreground">Loading graph…</div>,
});
export type { GNode, GLink } from "./graph-canvas";

export function GraphLegend({ labels }: { labels: string[] }) {
  return (
    <div className="flex flex-wrap gap-3 text-xs">
      {labels.map((l) => (
        <span key={l} className="flex items-center gap-1">
          <span className="inline-block size-3 rounded-full" style={{ background: NODE_COLORS[l] ?? "#999" }} />
          {l}
        </span>
      ))}
    </div>
  );
}
