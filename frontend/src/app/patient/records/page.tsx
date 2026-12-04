import { ComingSoon } from "@/components/coming-soon";

export default function Page() {
  return <ComingSoon title="My records" requirements="RD-006, RD-007, RD-008" endpoints={["GET /patients/{id}/diagnoses", "GET /patients/{id}/consents", "POST /appointments/{id}/evidence-files"]} notes="Tier 2." />;
}
