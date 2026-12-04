"use client";
// Doctor: a patient's full diagnosis timeline before diagnosing them. (RD-001 + compliance badges)
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { DiagnosisTimelineView } from "@/components/records/diagnosis-timeline";
import * as api from "@/lib/api";
import type { DiagnosisStatus, DiagnosisTimeline, Modality, PatientRead } from "@/lib/types";

const age = (birth: string) => Math.floor((Date.now() - new Date(birth).getTime()) / (365.25 * 24 * 3600 * 1000));

export default function PatientTimelinePage() {
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [patientId, setPatientId] = useState(1);
  const [modality, setModality] = useState<Modality | "">("");
  const [status, setStatus] = useState<DiagnosisStatus | "">("");
  const [data, setData] = useState<DiagnosisTimeline | null>(null);

  useEffect(() => {
    api.listPatients().then((p) => setPatients(p.items));
  }, []);

  const load = useCallback(() => {
    api
      .getDiagnosisTimeline(patientId, { modality: modality || undefined, status: status || undefined })
      .then(setData)
      .catch((e) => toast.error(e.message));
  }, [patientId, modality, status]);

  useEffect(() => {
    load();
  }, [load]);

  const p = patients.find((x) => x.patient_id === patientId);

  return (
    <div className="max-w-4xl space-y-5">
      <h1 className="text-2xl font-semibold">Patient timeline</h1>

      <div className="flex flex-wrap items-end gap-3 text-sm">
        <label className="space-y-1">
          <div className="font-medium">Patient</div>
          <select className="rounded-md border px-2 py-1.5" value={patientId} onChange={(e) => setPatientId(Number(e.target.value))}>
            {patients.map((x) => <option key={x.patient_id} value={x.patient_id}>#{x.patient_id} {x.full_name}</option>)}
          </select>
        </label>
        <label className="space-y-1">
          <div className="font-medium">Type</div>
          <select className="rounded-md border px-2 py-1.5" value={modality} onChange={(e) => setModality(e.target.value as Modality | "")}>
            <option value="">All</option>
            <option value="Remote">📹 Remote only</option>
            <option value="Offline">🚑 Home visit only</option>
          </select>
        </label>
        <label className="space-y-1">
          <div className="font-medium">Status</div>
          <select className="rounded-md border px-2 py-1.5" value={status} onChange={(e) => setStatus(e.target.value as DiagnosisStatus | "")}>
            <option value="">All</option>
            <option value="current">Current</option>
            <option value="past">Past</option>
          </select>
        </label>
      </div>

      {p && (
        <div className="rounded-lg border bg-neutral-50 p-3 text-sm">
          <b>#{p.patient_id} {p.full_name}</b> · age {age(p.birth_date)}
          {age(p.birth_date) < 18 && " (minor: records kept until 7 years after turning 18)"}
          {p.guardian_name && ` · guardian ${p.guardian_name}`}
          {p.identity_verified_at && ` · identity verified ${p.identity_verified_at.slice(0, 10)}`}
        </div>
      )}

      <p className="text-xs text-muted-foreground">🔒 Opening this timeline is recorded in the access log, as the electronic medical records rules require.</p>

      {data && <DiagnosisTimelineView diagnoses={data.diagnoses} mode="doctor" onChanged={load} />}
    </div>
  );
}
