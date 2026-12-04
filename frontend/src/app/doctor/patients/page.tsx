import { ComingSoon } from "@/components/coming-soon";

export default function Page() {
  return <ComingSoon title="Patient timeline" requirements="RD-001, RD-005, RD-009, DM-001, DM-005, DM-010" endpoints={["GET /patients/{id}/diagnoses", "GET /access-logs"]} notes="Tier 1. Badges: unsigned, retained until, integrity; viewers per evidence file." />;
}
