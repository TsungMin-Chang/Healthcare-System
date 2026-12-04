import { ComingSoon } from "@/components/coming-soon";

export default function Page() {
  return <ComingSoon title="My route" requirements="SD-005, RT-002, RT-006" endpoints={["GET /routes?patrol_car_id=…", "GET /travel-estimates", "POST /traffic-events"]} notes="Tier 2." />;
}
