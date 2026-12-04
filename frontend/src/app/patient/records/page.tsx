"use client";
// Patient: my own diagnoses, medication and evidence files, and nobody else's. (RD-007)
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { DiagnosisTimelineView } from "@/components/records/diagnosis-timeline";
import * as api from "@/lib/api";
import { DEMO_IDENTITY } from "@/lib/roles";
import type { DiagnosisTimeline } from "@/lib/types";

export default function MyRecordsPage() {
  const [data, setData] = useState<DiagnosisTimeline | null>(null);
  const load = useCallback(() => {
    api.getDiagnosisTimeline(DEMO_IDENTITY.patient_id).then(setData).catch((e) => toast.error(e.message));
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="max-w-4xl space-y-5">
      <h1 className="text-2xl font-semibold">My records</h1>
      <p className="text-sm text-muted-foreground">
        Your diagnoses, medication and files. You can see who has opened your files. Consent settings and symptom uploads are coming next.
      </p>
      {data && <DiagnosisTimelineView diagnoses={data.diagnoses} mode="patient" onChanged={load} />}
    </div>
  );
}
