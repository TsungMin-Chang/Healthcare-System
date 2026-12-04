import { ComingSoon } from "@/components/coming-soon";

export default function Page() {
  return <ComingSoon title="Dispatch & reassignment" requirements="RT-005 to RT-010, SY-001" endpoints={["GET /emergency-alerts", "POST /emergency-alerts/{id}/dispatches", "PATCH /dispatches/{id}", "GET /reassignment-proposals", "POST /reassignments"]} notes="Tier 2. Old plan vs new plan side by side." />;
}
