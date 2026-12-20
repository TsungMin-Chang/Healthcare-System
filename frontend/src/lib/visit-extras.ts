// Extra facts shown on visit cards: the department's name, and the diagnosis written for a visit.
import { useEffect, useState } from "react";
import * as api from "@/lib/api";

// ---------- department names ("GEN" -> "General"), loaded once per page load ----------
let specialtyCache: Promise<Record<string, string>> | null = null;
const loadSpecialties = () =>
  (specialtyCache ??= api.listSpecialties()
    .then((list) => Object.fromEntries(list.map((s) => [s.specialty_code, s.name])))
    .catch(() => { specialtyCache = null; return {}; }));

/** code -> name lookup; falls back to the code until the list has loaded. */
export function useSpecialtyName() {
  const [names, setNames] = useState<Record<string, string>>({});
  useEffect(() => { let live = true; loadSpecialties().then((n) => { if (live) setNames(n); }); return () => { live = false; }; }, []);
  return (code?: string | null) => (code ? names[code] ?? code : "");
}

// ---------- the diagnosis of each visit (RD-001/RD-007: one diagnosis per appointment) ----------
export type VisitDiagnosis = { diagnosis_id: number; is_signed: boolean; signed_at?: string | null };

/** appointment_id -> its diagnosis, from the patients' timelines. Patients we may not read are skipped. */
export async function diagnosesByAppointment(patientIds: number[]): Promise<Record<number, VisitDiagnosis>> {
  const out: Record<number, VisitDiagnosis> = {};
  const timelines = await Promise.all([...new Set(patientIds)].map((id) => api.getDiagnosisTimeline(id).catch(() => null)));
  for (const t of timelines)
    for (const d of t?.diagnoses ?? [])
      if (d.appointment_id) out[d.appointment_id] = { diagnosis_id: d.diagnosis_id, is_signed: d.is_signed, signed_at: d.signed_at };
  return out;
}
