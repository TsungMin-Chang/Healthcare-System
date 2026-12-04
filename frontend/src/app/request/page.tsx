import { ComingSoon } from "@/components/coming-soon";

export default function Page() {
  return <ComingSoon title="Request care → options → book" requirements="PAT-002, GFR-007 to GFR-011 (main graph demo)" endpoints={["POST /care-requests", "GET /care-requests/{id}/options", "POST /appointments"]} notes="Tier 1. Mock option with slot 204 returns 409 to demo the double-booking state." />;
}
