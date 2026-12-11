"use client";
// Patient: my own diagnoses, medication and evidence files, and nobody else's. (RD-007)
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ShowGraph } from "@/components/graph/show-graph";
import { DiagnosisTimelineView } from "@/components/records/diagnosis-timeline";
import * as api from "@/lib/api";
import { useAuth } from "@/components/layout/role-provider";
import type { DiagnosisTimeline } from "@/lib/types";

export default function MyRecordsPage() {
  const { user } = useAuth();
  const patientId = user?.patient_id ?? 1;
  const [data, setData] = useState<DiagnosisTimeline | null>(null);
  const load = useCallback(() => {
    api.getDiagnosisTimeline(patientId).then(setData).catch((e) => toast.error(e.message));
  }, [patientId]);
  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="max-w-4xl space-y-5">
      <h1 className="text-2xl font-semibold">My records</h1>
      <p className="text-sm text-muted-foreground">
        Your diagnoses, medication and files. You can see who has opened your files. Consent settings and symptom uploads are coming next.
      </p>
      <ShowGraph type="patient" id={patientId} label="Show my connections" />
      {data && <DiagnosisTimelineView diagnoses={data.diagnoses} mode="patient" onChanged={load} />}
    </div>
  );
}
