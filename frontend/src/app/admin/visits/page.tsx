import { ComingSoon } from "@/components/coming-soon";

export default function Page() {
  return <ComingSoon title="Day visits" requirements="ADM-001" endpoints={["GET /appointments", "GET /crew-assignments"]} notes="Tier 3." />;
}
