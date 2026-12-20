"use client";
// Doctor: a patient's medical records before diagnosing them. (RD-001 + compliance badges)
// Search by medical record ID or patient ID; each card shows its IDs and the patient's name.
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/components/layout/role-provider";
import { UnsignedList } from "@/components/setup-forms";
import { toast } from "sonner";
import { ShowGraph } from "@/components/graph/show-graph";
import { DiagnosisTimelineView } from "@/components/records/diagnosis-timeline";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import { CARE_TYPES } from "@/lib/modality";
import type { DiagnosisStatus, DiagnosisTimeline, Modality, PatientRead } from "@/lib/types";
import { fmtDate } from "@/lib/time";

const age = (birth: string) => Math.floor((Date.now() - new Date(birth).getTime()) / (365.25 * 24 * 3600 * 1000));

export default function PatientTimelinePage() {
  const { user } = useAuth();
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [changes, setChanges] = useState(0); // bumps after a sign / status change, to refresh the unsigned list
  const [patientId, setPatientId] = useState<number | null>(null); // nothing until the doctor picks or a link says who
  const [modality, setModality] = useState<Modality | "">("");
  const [status, setStatus] = useState<DiagnosisStatus | "">("");
  const [data, setData] = useState<DiagnosisTimeline | null>(null);

  // search
  const [searchBy, setSearchBy] = useState<"record" | "patient">("record");
  const [query, setQuery] = useState("");
  const [onlyRecord, setOnlyRecord] = useState<number | null>(null);
  const [fromAppt, setFromAppt] = useState<number | null>(null); // the visit a link came from (Today)

  useEffect(() => {
    api.listPatients().then((p) => setPatients(p.items)).catch((e) => toast.error((e as Error).message));
    // Links from Today / New diagnosis: /doctor/patients?patient=14&record=60
    const q = new URLSearchParams(window.location.search);
    const pid = Number(q.get("patient")), rid = Number(q.get("record")), aid = Number(q.get("appointment"));
    // eslint-disable-next-line react-hooks/set-state-in-effect -- read the link once, after mount
    if (pid > 0) setPatientId(pid);
    if (rid > 0) setOnlyRecord(rid);
    if (aid > 0) setFromAppt(aid);
  }, []);

  const load = useCallback(() => {
    if (!patientId) return; // cleared in the patient picker
    api
      .getDiagnosisTimeline(patientId, { modality: modality || undefined, status: status || undefined })
      .then(setData)
      .catch((e) => {
        setData(null);
        // RD-009: a doctor sees only the records of patients they treat.
        toast.error(e instanceof ApiError && e.status === 403 ? `You can only open records of patients you treat (patient #${patientId} isn't one).` : e.message);
      });
  }, [patientId, modality, status]);

  useEffect(() => {
    load();
  }, [load]);

  const search = async () => {
    const id = Number(query.trim().replace(/^#/, ""));
    if (!Number.isInteger(id) || id < 1) return toast.error("Type a number, e.g. 4");
    if (searchBy === "patient") {
      if (!patients.some((p) => p.patient_id === id)) return toast.error(`No patient #${id}.`);
      setOnlyRecord(null);
      setPatientId(id);
      return;
    }
    try {
      const d = await api.getDiagnosis(id); // tells us which patient the record belongs to
      setModality(""); setStatus("");
      setPatientId(d.patient_id);
      setOnlyRecord(id);
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const p = patients.find((x) => x.patient_id === patientId);
  const shown = data ? (onlyRecord ? data.diagnoses.filter((d) => d.diagnosis_id === onlyRecord) : data.diagnoses) : [];

  return (
    <div className="max-w-4xl space-y-5">
      <h1 className="text-2xl font-semibold">Medical records</h1>
      <UnsignedList doctorId={user?.doctor_id ?? 1} compact reloadKey={changes}
        onOpen={(pid, rid) => { setFromAppt(null); setModality(""); setStatus(""); setPatientId(pid); setOnlyRecord(rid); }} />

      {/* search */}
      <form className="flex flex-wrap items-end gap-2 rounded-lg border bg-[var(--muted)] p-3 text-sm" onSubmit={(e) => { e.preventDefault(); search(); }}>
        <label className="space-y-1">
          <div className="font-medium">Search by</div>
          <select className="rounded-md border bg-white px-2 py-1.5" value={searchBy} onChange={(e) => setSearchBy(e.target.value as "record" | "patient")}>
            <option value="record">Medical record ID</option>
            <option value="patient">Patient ID</option>
          </select>
        </label>
        <label className="flex-1 space-y-1">
          <div className="font-medium">ID</div>
          <input className="w-full rounded-md border bg-white px-2 py-1.5" inputMode="numeric" value={query} onChange={(e) => setQuery(e.target.value)}
            placeholder={searchBy === "record" ? "e.g. 3" : "e.g. 1"} />
        </label>
        <Button type="submit">Search</Button>
      </form>

      <div className="flex flex-wrap items-end gap-3 text-sm">
        <label className="space-y-1">
          <div className="font-medium">Patient</div>
          <select className="rounded-md border px-2 py-1.5" value={patientId ?? ""} onChange={(e) => { setOnlyRecord(null); setFromAppt(null); setData(null); setPatientId(e.target.value ? Number(e.target.value) : null); }}>
            <option value="">Choose a patient…</option>
            {patients.map((x) => <option key={x.patient_id} value={x.patient_id}>#{x.patient_id} {x.full_name}</option>)}
          </select>
        </label>
        <label className="space-y-1">
          <div className="font-medium">Type</div>
          <select className="rounded-md border px-2 py-1.5" value={modality} onChange={(e) => setModality(e.target.value as Modality | "")}>
            <option value="">All</option>
            {CARE_TYPES.map((t) => <option key={t.value} value={t.value}>{t.icon} {t.label} only</option>)}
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
        <Button variant="outline" disabled={!patientId} onClick={() => { setOnlyRecord(null); load(); }}>Search</Button>
      </div>

      {p && (
        <div className="rounded-lg border bg-[var(--muted)] p-3 text-sm">
          <b>#{p.patient_id} {p.full_name}</b> · age {age(p.birth_date)}
          {age(p.birth_date) < 18 && " (minor: records kept until 7 years after turning 18)"}
          {p.guardian_name && ` · guardian ${p.guardian_name}`}
          {p.identity_verified_at && ` · identity verified ${fmtDate(p.identity_verified_at)}`}
          <div className="mt-2"><ShowGraph type="patient" id={p.patient_id} label="Show this patient in the graph" /></div>
        </div>
      )}

      <p className="text-xs text-muted-foreground">🔒 Opening these records is recorded in the access log, as the electronic medical records rules require.</p>

      {fromAppt && !onlyRecord && data && (
        <div className="rounded-md bg-[var(--muted)] px-3 py-2 text-sm">
          📝 <b>Appt #{fromAppt}</b> has no medical record yet.{" "}
          {shown.length ? "Below are this patient's earlier medical records." : "This patient has no medical records yet."}
        </div>
      )}
      {onlyRecord && (
        <div className="flex items-center gap-3 rounded-md bg-[var(--info-bg)] px-3 py-2 text-sm text-[var(--info)]">
          Showing medical record #{onlyRecord}{fromAppt ? ` (for Appt #${fromAppt})` : ""} only.
          <button className="font-medium underline" onClick={() => { setOnlyRecord(null); setFromAppt(null); }}>Show all of this patient&apos;s records</button>
        </div>
      )}

      {data && <DiagnosisTimelineView diagnoses={shown} mode="doctor" onChanged={() => { load(); setChanges((n) => n + 1); }} patientName={p?.full_name} expandId={onlyRecord} />}
    </div>
  );
}
