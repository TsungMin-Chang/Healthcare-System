import { ComingSoon } from "@/components/coming-soon";

export default function Page() {
  return <ComingSoon title="Expiring records" requirements="DM-002, DM-003" endpoints={["GET /expiring-records", "POST /destruction-requests", "PATCH /destruction-requests/{id}"]} notes="Tier 1." />;
}
