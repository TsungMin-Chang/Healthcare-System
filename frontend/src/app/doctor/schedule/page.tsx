import { ComingSoon } from "@/components/coming-soon";

export default function Page() {
  return <ComingSoon title="My schedule" requirements="RT-008, RT-005" endpoints={["GET /doctors/{id}/slots", "POST /resource-unavailabilities", "POST /emergency-alerts"]} notes="Tier 2." />;
}
