import { ComingSoon } from "@/components/coming-soon";

export default function Page() {
  return <ComingSoon title="New remote diagnosis" requirements="RD-002, RD-003, RD-004, DM-007" endpoints={["GET /patients/{id}/consent-status", "POST /diagnoses", "POST /diagnoses/{id}/evidence-files"]} notes="Tier 1. Wizard: identity check → consent check → form → upload." />;
}
