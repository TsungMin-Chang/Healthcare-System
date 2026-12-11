"use client";
// "Show graph" button (GFR-012, v3): the graph only appears when asked for.
// The backend limits what each role may see (patient: themselves, doctor: their patients, crew: their car, admin: all).
import { useState } from "react";
import { toast } from "sonner";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import type { GraphEntityType, GraphNeighborhood } from "@/lib/types";
import { GraphLegend, GraphView } from "./index";

export function ShowGraph({ type, id, label = "Show graph", height = 420 }: { type: GraphEntityType; id: number; label?: string; height?: number }) {
  const [data, setData] = useState<GraphNeighborhood | null>(null);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);

  const toggle = async () => {
    if (open) return setOpen(false);
    setLoading(true);
    try {
      setData(await api.getNeighborhood(type, id, 2));
      setOpen(true);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const nodes = (data?.nodes ?? []).map((n) => ({ id: n.id, label: n.label, name: `${n.label} #${n.source_id}`, highlight: n.id === data?.center.id }));
  const links = (data?.edges ?? []).map((e) => ({ source: e.source, target: e.target, type: e.type }));

  return (
    <div className="space-y-2">
      <Button size="sm" variant="outline" onClick={toggle} disabled={loading}>
        {loading ? "Loading graph…" : open ? "Hide graph" : `🕸 ${label}`}
      </Button>
      {open && data && (
        <div className="space-y-2">
          {data.graph_may_be_stale && <StatusBadge value="stale" label="graph may be out of date" />}
          <GraphView nodes={nodes} links={links} height={height} dimOthers={false} />
          <GraphLegend labels={[...new Set(nodes.map((n) => n.label))]} />
          <p className="text-xs text-muted-foreground">{data.nodes.length} nodes · {data.edges.length} relationships. Hover a line to see its type. The graph stores IDs only, no names.</p>
        </div>
      )}
    </div>
  );
}
