import { ComingSoon } from "@/components/coming-soon";

export default function Page() {
  return <ComingSoon title="Graph explorer" requirements="GFR-012" endpoints={["GET /graph/neighborhoods"]} notes="Tier 1. Use react-force-graph-2d; show node type + record ID only (no names in the graph)." />;
}
