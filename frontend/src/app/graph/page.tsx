"use client";
// Graph explorer: everything connected to a patient, appointment or patrol car, up to 2 hops. (GFR-012)
// The graph only holds IDs and a few properties; clinical details stay in PostgreSQL.
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { GraphLegend, GraphView } from "@/components/graph";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import type { GraphEntityType, GraphNeighborhood } from "@/lib/types";

const TYPES: { value: GraphEntityType; label: string }[] = [
  { value: "patient", label: "Patient" },
  { value: "appointment", label: "Appointment" },
  { value: "patrol_car", label: "Patrol car" },
];

function Explorer() {
  const params = useSearchParams();
  const [initial] = useState(() => ({
    type: (params.get("type") as GraphEntityType) ?? "patient",
    id: Number(params.get("id") ?? 1),
  }));
  const [type, setType] = useState<GraphEntityType>(initial.type);
  const [id, setId] = useState(initial.id);
  const [depth, setDepth] = useState(2);
  const [data, setData] = useState<GraphNeighborhood | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await api.getNeighborhood(type, id, depth));
    } catch (e) {
      toast.error((e as Error).message);
    }
  }, [type, id, depth]);

  // Load once when the page opens (e.g. coming from "See it in the graph"); later loads use the Show button.
  useEffect(() => {
    api.getNeighborhood(initial.type, initial.id, 2).then(setData).catch((e) => toast.error(e.message));
  }, [initial]);

  const nodes = (data?.nodes ?? []).map((n) => ({
    id: n.id,
    label: n.label,
    name: `${n.label} #${n.source_id}`,
    highlight: n.id === data?.center.id,
  }));
  const links = (data?.edges ?? []).map((e) => ({ source: e.source, target: e.target, type: e.type }));
  const labels = [...new Set(nodes.map((n) => n.label))];

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Graph explorer</h1>
      <div className="flex flex-wrap items-end gap-3 text-sm">
        <label className="space-y-1">
          <div className="font-medium">Start from</div>
          <select className="rounded-md border px-2 py-1.5" value={type} onChange={(e) => setType(e.target.value as GraphEntityType)}>
            {TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          </select>
        </label>
        <label className="space-y-1">
          <div className="font-medium">ID</div>
          <input type="number" min={1} className="w-24 rounded-md border px-2 py-1.5" value={id} onChange={(e) => setId(Number(e.target.value))} />
        </label>
        <label className="space-y-1">
          <div className="font-medium">Hops</div>
          <select className="rounded-md border px-2 py-1.5" value={depth} onChange={(e) => setDepth(Number(e.target.value))}>
            <option value={1}>1</option>
            <option value={2}>2</option>
          </select>
        </label>
        <Button onClick={load}>Show</Button>
        {data?.graph_may_be_stale && <StatusBadge value="stale" label="graph may be out of date" />}
        {data?.truncated && <span className="text-xs text-amber-700">Showing the first 50 nodes only</span>}
      </div>

      {data && (
        <>
          <GraphView nodes={nodes} links={links} height={480} dimOthers={false} />
          <GraphLegend labels={labels} />
          <p className="text-xs text-muted-foreground">
            {data.nodes.length} nodes · {data.edges.length} relationships. Hover a line to see its type. Names are not stored in the graph (privacy); open a record to see details.
          </p>
        </>
      )}
    </div>
  );
}

export default function GraphPage() {
  // useSearchParams needs a Suspense boundary in the App Router.
  return (
    <Suspense>
      <Explorer />
    </Suspense>
  );
}
