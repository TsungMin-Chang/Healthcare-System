"use client";
// Force-directed graph drawing. Load it through components/graph/index.tsx (browser only).
import { useEffect, useRef, useState } from "react";
import ForceGraph2D from "react-force-graph-2d";
import { NODE_COLORS } from "./colors";

export type GNode = { id: string; label: string; name: string; highlight?: boolean };
export type GLink = { source: string; target: string; type: string; highlight?: boolean };



// dimOthers: fade everything that isn't highlighted (used on the booking page to spotlight one option).
export default function GraphCanvas({ nodes, links, height = 460, dimOthers = true }: { nodes: GNode[]; links: GLink[]; height?: number; dimOthers?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(600);
  useEffect(() => {
    const ro = new ResizeObserver(([e]) => setWidth(e.contentRect.width));
    if (box.current) ro.observe(box.current);
    return () => ro.disconnect();
  }, []);
  const anyHighlight = dimOthers && nodes.some((n) => n.highlight);

  return (
    <div ref={box} className="overflow-hidden rounded-lg border bg-white">
      <ForceGraph2D
        // the library mutates the objects it gets, so hand it fresh copies
        graphData={{ nodes: nodes.map((n) => ({ ...n })), links: links.map((l) => ({ ...l })) }}
        width={width}
        height={height}
        cooldownTicks={80}
        linkLabel={(l) => (l as GLink).type}
        linkDirectionalArrowLength={4}
        linkDirectionalArrowRelPos={1}
        linkColor={(l) => ((l as GLink).highlight ? "#111" : anyHighlight ? "#e2e8f0" : "#94a3b8")}
        linkWidth={(l) => ((l as GLink).highlight ? 2.5 : 1)}
        nodeCanvasObject={(node, ctx, scale) => {
          const n = node as GNode & { x: number; y: number };
          const dim = anyHighlight && !n.highlight;
          ctx.globalAlpha = dim ? 0.25 : 1;
          ctx.beginPath();
          ctx.arc(n.x, n.y, n.highlight ? 7 : 5, 0, 2 * Math.PI);
          ctx.fillStyle = NODE_COLORS[n.label] ?? "#999";
          ctx.fill();
          if (n.highlight) { ctx.lineWidth = 2 / scale; ctx.strokeStyle = "#111"; ctx.stroke(); }
          ctx.font = `${11 / scale}px sans-serif`;
          ctx.textAlign = "center";
          ctx.fillStyle = "#111";
          ctx.fillText(n.name, n.x, n.y + 14 / scale);
          ctx.globalAlpha = 1;
        }}
      />
    </div>
  );
}
