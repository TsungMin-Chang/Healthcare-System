import { ComingSoon } from "@/components/coming-soon";

export default function Page() {
  return <ComingSoon title="Notifications" requirements="RT-011, RT-012" endpoints={["GET /notifications", "PATCH /notifications/{id}", "GET /appointments/{id}/alternatives"]} notes="Tier 2." />;
}
