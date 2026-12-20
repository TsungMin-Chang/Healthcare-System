"use client";
// New diagnosis for any of the 3 services (hospital, home visit, remote), as a step-by-step wizard.
// The rules differ by service (v3 table "Which diagnosis rules apply"): identity in person vs on video,
// telemedicine consent only for remote, recording consent whenever images or video are stored.
// 1 appointment → 2 identity check (RD-004) → 3 consent (RD-006, DM-007) → 4 diagnosis (RD-002) → 5 evidence (RD-003, DM-010) → done (DM-005 sign).
import Link from "next/link";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { DEMO_DATE } from "@/mocks/data";
import { useAuth } from "@/components/layout/role-provider";
import { careLabel, isRemote } from "@/lib/modality";
import { CONSENT_TEXTS } from "@/lib/consents";
import { diagnosesByAppointment, type VisitDiagnosis } from "@/lib/visit-extras";
import type { AppointmentRead, ConsentType, DiagnosisRead, EvidenceFileRead, MedicationIn, PatientRead } from "@/lib/types";
import { fmtTime, windowLabel } from "@/lib/time";

const STEPS = ["Appointment", "Identity", "Consent", "Diagnosis", "Evidence", "Done"];
const ID_METHODS_VIDEO = ["NHI card shown on video", "National ID card shown on video", "Known patient, confirmed by guardian on video", "Other (describe in summary)"];
const ID_METHODS_IN_PERSON = ["NHI card checked in person", "National ID card checked in person", "Known patient, confirmed by guardian in person", "Other (describe in summary)"];
// ICD-10 format, e.g. J06.9, R05, M54.5
const ICD10 = /^[A-TV-Z][0-9][0-9AB](\.[0-9A-TV-Z]{1,4})?$/;
const MAX_MB = 200;
const PURPOSE: Record<ConsentType, string> = { diagnosis: "clinical_record", recording: "recording", sharing: "sharing" };
const hhmm = (iso: string) => fmtTime(iso);
const age = (birth: string) => Math.floor((Date.now() - new Date(birth).getTime()) / (365.25 * 24 * 3600 * 1000));
const input = "w-full rounded-md border px-2 py-1.5 text-sm";

export default function NewDiagnosisPage() {
  const { user } = useAuth();
  const doctorId = user?.doctor_id ?? 1;
  const [step, setStep] = useState(0);
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [appts, setAppts] = useState<AppointmentRead[]>([]);
  const [appt, setAppt] = useState<AppointmentRead | null>(null);
  const [written, setWritten] = useState<Record<number, VisitDiagnosis>>({}); // visits that already have their diagnosis
  const patient = patients.find((p) => p.patient_id === appt?.patient_id);

  // step 2
  const [idMethod, setIdMethod] = useState("");
  const [idConfirmed, setIdConfirmed] = useState(false);
  // step 3
  const [consent, setConsent] = useState<Record<ConsentType, boolean>>({ diagnosis: false, recording: false, sharing: false });
  // step 4
  const [form, setForm] = useState({ symptoms: "", disease_name: "", icd10_code: "", treatment: "", summary: "", is_human_trial: false });
  const [meds, setMeds] = useState<MedicationIn[]>([]);
  const [saving, setSaving] = useState(false);
  const [diagnosis, setDiagnosis] = useState<DiagnosisRead | null>(null);
  const [signedAt, setSignedAt] = useState<string | null>(null);
  const [signing, setSigning] = useState(false);
  // step 5
  const [uploads, setUploads] = useState<EvidenceFileRead[]>([]);
  const [uploading, setUploading] = useState(false);


  const loadConsent = async (a: AppointmentRead) => {
    const types: ConsentType[] = ["diagnosis", "recording", "sharing"];
    const res = await Promise.all(types.map((t) => api.getConsentStatus(a.patient_id, t, a.appointment_id)));
    setConsent(Object.fromEntries(res.map((r) => [r.consent_type, r.active])) as Record<ConsentType, boolean>);
  };

  const pickAppointment = async (a: AppointmentRead) => {
    setAppt(a);
    setIdMethod(""); setIdConfirmed(false); setDiagnosis(null); setSignedAt(null); setUploads([]); setMeds([]);
    setForm({ symptoms: "", disease_name: "", icd10_code: "", treatment: "", summary: "", is_human_trial: false });
    await loadConsent(a);
    setStep(1);
  };

  useEffect(() => {
    api.listPatients().then((p) => setPatients(p.items)).catch((e) => toast.error((e as Error).message));
    api.listAppointments({ date: DEMO_DATE, doctor_id: doctorId, limit: 200, hide_cancelled: true }).then(async (p) => {
      // Cancelled and rescheduled visits get no diagnosis.
      const rows = p.items.filter((a) => a.status !== "cancelled" && a.status !== "rescheduled")
        .sort((x, y) => x.scheduled_start.localeCompare(y.scheduled_start));
      setAppts(rows);
      const w = await diagnosesByAppointment(rows.map((a) => a.patient_id));
      setWritten(w);
      // From Today's "New diagnosis": /doctor/diagnose?appointment=42 starts that visit straight away.
      const want = Number(new URLSearchParams(window.location.search).get("appointment"));
      const a = rows.find((x) => x.appointment_id === want);
      if (a && !w[a.appointment_id] && !a.has_diagnosis) pickAppointment(a);
      else if (want && a) toast.info(`Appt #${want} already has medical record #${w[want].diagnosis_id}.`);
    }).catch((e) => toast.error((e as Error).message));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once per doctor; pickAppointment only resets this page's state
  }, [doctorId]);

  const recordConsent = async (type: ConsentType, given_by_name: string, relationship: "self" | "guardian" | "agent", method: "e_signature" | "checkbox" | "verbal_recorded" | "paper_scanned", proof: string) => {
    if (!appt) return;
    try {
      await api.giveConsent(appt.patient_id, { consent_type: type, purpose_code: PURPOSE[type], appointment_id: appt.appointment_id, given_by_name, relationship, method, proof });
      toast.success(`${type} consent recorded`);
      await loadConsent(appt);
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const remote = isRemote(appt?.modality);
  // Remote needs explicit telemedicine consent; in person, the hospital's normal consent covers the diagnosis.
  const diagnosisConsentOk = remote ? consent.diagnosis : true;

  const icdOk = !form.icd10_code || ICD10.test(form.icd10_code.toUpperCase());
  // Medication is optional, but a row that was added must be filled in completely (or removed with ✕).
  const medFilled = (m: MedicationIn) => !!m.drug_name.trim() && !!m.dose?.trim() && !!m.frequency?.trim() && !!m.duration_days && m.duration_days > 0;
  const medsOk = meds.every(medFilled);

  const save = async () => {
    if (!appt) return;
    setSaving(true);
    try {
      const d = await api.createDiagnosis({
        patient_id: appt.patient_id, appointment_id: appt.appointment_id, modality: appt.modality,
        identity_check_method: idMethod,
        symptoms: form.symptoms || null, disease_name: form.disease_name,
        icd10_code: form.icd10_code ? form.icd10_code.toUpperCase() : null,
        treatment: form.treatment || null, summary: form.summary || null,
        medications: meds, is_human_trial: form.is_human_trial, purpose_code: "clinical_record",
      });
      setDiagnosis(d);
      toast.success(`Medical record #${d.diagnosis_id} saved`);
      setStep(4);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const sign = async () => {
    if (!diagnosis) return;
    setSigning(true);
    try {
      const r = await api.signDiagnosis(diagnosis.diagnosis_id);
      setSignedAt(r.signed_at);
      toast.success("Record signed");
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setSigning(false);
    }
  };

  const upload = async (file: File) => {
    if (!diagnosis) return;
    if (!/^(image|video)\//.test(file.type)) return toast.error("Only images and videos can be uploaded.");
    if (file.size > MAX_MB * 1_000_000) return toast.error(`File is larger than ${MAX_MB} MB.`);
    setUploading(true);
    try {
      const f = await api.uploadDiagnosisEvidence(diagnosis.diagnosis_id, file, file.type.startsWith("video") ? "video" : "image", new Date().toISOString());
      setUploads((u) => [...u, f]);
      toast.success(`${file.name} uploaded and fingerprinted`);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="max-w-3xl space-y-6">
      <h1 className="text-2xl font-semibold">New medical record</h1>

      {/* stepper */}
      <ol className="flex flex-wrap gap-2 text-xs">
        {STEPS.map((s, i) => (
          <li key={s} className={`rounded-full px-3 py-1 ${i === step ? "bg-neutral-900 text-white" : i < step ? "bg-emerald-100 text-emerald-800" : "bg-neutral-100 text-neutral-500"}`}>
            {i < step ? "✓ " : `${i + 1}. `}{s}
          </li>
        ))}
      </ol>

      {appt && patient && step > 0 && (
        <div className="rounded-lg border bg-neutral-50 p-3 text-sm">
          {careLabel(appt.modality)} · Appointment #{appt.appointment_id} · {hhmm(appt.scheduled_start)}–{hhmm(appt.scheduled_end)} · <b>#{patient.patient_id} {patient.full_name}</b>, age {age(patient.birth_date)}
          {patient.guardian_name && ` · guardian ${patient.guardian_name}`}
          {(appt as AppointmentRead & { video_link?: string | null }).video_link && (
            <a href={(appt as AppointmentRead & { video_link?: string | null }).video_link!} target="_blank" rel="noreferrer"
              className="ml-3 inline-block rounded-md bg-[var(--brand-primary)] px-2.5 py-1 text-xs font-medium text-white hover:bg-[var(--brand-primary-hover)]">
              📹 Join video call
            </a>
          )}
        </div>
      )}

      {/* 1. appointment */}
      {step === 0 && (
        <section className="space-y-3">
          <p className="text-sm text-muted-foreground">Your appointments on {DEMO_DATE}. Pick the one you are starting.</p>
          {appts.length === 0 && <p className="text-sm text-muted-foreground">No appointments today.</p>}
          {appts.map((a) => {
            const p = patients.find((x) => x.patient_id === a.patient_id);
            const done = written[a.appointment_id] ?? (a.has_diagnosis ? { diagnosis_id: 0, is_signed: false } : undefined); // one medical record per visit
            const label = <span><b>{a.time_window ? `${windowLabel(a.time_window)}${a.queue_number ? ` · #${a.queue_number}` : ""}` : hhmm(a.scheduled_start)}</b> · {careLabel(a.modality)} · #{a.patient_id} {p?.full_name}{p && age(p.birth_date) < 18 && " (minor)"}</span>;
            return done ? (
              <div key={a.appointment_id} className="flex w-full items-center justify-between rounded-lg border bg-[var(--muted)] p-4 text-sm text-muted-foreground">
                {label}
                <span>{done.is_signed ? "✅" : "✍️"} Medical record{done.diagnosis_id ? ` #${done.diagnosis_id}` : ""} already written · {done.is_signed ? "signed" : "not signed yet"} · <a href={`/doctor/patients?patient=${a.patient_id}&appointment=${a.appointment_id}&record=${done.diagnosis_id}`} className="underline">open in Medical records</a></span>
              </div>
            ) : (
              <button key={a.appointment_id} onClick={() => pickAppointment(a)} className="flex w-full items-center justify-between rounded-lg border p-4 text-left text-sm hover:bg-neutral-50">
                {label}
                <span className="text-muted-foreground">Appt #{a.appointment_id} →</span>
              </button>
            );
          })}
        </section>
      )}

      {/* 2. identity */}
      {step === 1 && (
        <section className="space-y-4 rounded-lg border p-4 text-sm">
          <h2 className="font-medium">{remote ? "Confirm who is on the video" : "Confirm who is in front of you"}</h2>
          <label className="block space-y-1">
            <span>How did you check the patient&apos;s identity?</span>
            <select className={input} value={idMethod} onChange={(e) => setIdMethod(e.target.value)}>
              <option value="">Choose a method…</option>
              {(remote ? ID_METHODS_VIDEO : ID_METHODS_IN_PERSON).map((m) => <option key={m}>{m}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={idConfirmed} onChange={(e) => setIdConfirmed(e.target.checked)} />
            I confirm the person {remote ? "on video" : "in front of me"} is patient #{appt?.patient_id} {patient?.full_name}.
          </label>
          <p className="text-xs text-muted-foreground">Your own identity comes from your login, not from this form.</p>
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => setStep(0)}>Back</Button>
            <Button disabled={!idMethod || !idConfirmed} onClick={() => setStep(2)}>Next</Button>
          </div>
        </section>
      )}

      {/* 3. consent */}
      {step === 2 && patient && (
        <section className="space-y-4 rounded-lg border p-4 text-sm">
          <h2 className="font-medium">Consent</h2>
          {(["diagnosis", "recording", "sharing"] as ConsentType[]).map((t) => (
            <ConsentRow key={t} type={t} active={consent[t]} patient={patient} onRecord={recordConsent} remote={remote} />
          ))}
          {!consent.recording && diagnosisConsentOk && (
            <p className="rounded-md bg-amber-50 p-2 text-amber-800">No recording consent: you can save the diagnosis, but uploading video or photos will be blocked.</p>
          )}
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => setStep(1)}>Back</Button>
            {/* if the diagnosis is already saved (came back to add recording consent), jump straight to evidence */}
            <Button disabled={!diagnosisConsentOk} onClick={() => setStep(diagnosis ? 4 : 3)}>Next</Button>
          </div>
        </section>
      )}

      {/* 4. diagnosis */}
      {step === 3 && (
        <section className="space-y-4 rounded-lg border p-4 text-sm">
          <h2 className="font-medium">Diagnosis</h2>
          <label className="block space-y-1"><span>Symptoms</span>
            <textarea className={input} rows={2} value={form.symptoms} onChange={(e) => setForm({ ...form, symptoms: e.target.value })} placeholder="e.g. Dry cough for 5 days, no fever" />
          </label>
          <div className="grid grid-cols-[1fr_160px] gap-3">
            <label className="space-y-1"><span>Diagnosis *</span>
              <input className={input} value={form.disease_name} onChange={(e) => setForm({ ...form, disease_name: e.target.value })} placeholder="e.g. Acute bronchitis" />
            </label>
            <label className="space-y-1"><span>ICD-10 code</span>
              <input className={`${input} font-mono ${icdOk ? "" : "border-red-500"}`} value={form.icd10_code} onChange={(e) => setForm({ ...form, icd10_code: e.target.value })} placeholder="J20.9" />
              {!icdOk && <span className="text-xs text-red-600">Format like J20.9 or R05</span>}
            </label>
          </div>
          <label className="block space-y-1"><span>Treatment</span>
            <input className={input} value={form.treatment} onChange={(e) => setForm({ ...form, treatment: e.target.value })} placeholder="e.g. Rest, fluids, follow-up in 3 days" />
          </label>

          <div className="space-y-2">
            <div>Medication</div>
            {meds.map((m, i) => (
              <div key={i} className="grid grid-cols-[1fr_90px_1fr_70px_auto] gap-2">
                {(["drug_name", "dose", "frequency"] as const).map((k) => (
                  <input key={k} className={`${input} ${(m[k] as string)?.trim() ? "" : "border-red-400"}`} placeholder={k.replace("_", " ")} value={(m[k] as string) ?? ""}
                    onChange={(e) => setMeds(meds.map((x, j) => (j === i ? { ...x, [k]: e.target.value } : x)))} />
                ))}
                <input className={`${input} ${m.duration_days && m.duration_days > 0 ? "" : "border-red-400"}`} type="number" min={1} placeholder="days" value={m.duration_days ?? ""}
                  onChange={(e) => setMeds(meds.map((x, j) => (j === i ? { ...x, duration_days: e.target.value ? Number(e.target.value) : null } : x)))} />
                <Button variant="ghost" size="sm" onClick={() => setMeds(meds.filter((_, j) => j !== i))}>✕</Button>
              </div>
            ))}
            {!medsOk && <p className="text-xs text-red-600">Fill in every medication field, or remove the empty row with ✕.</p>}
            <Button variant="outline" size="sm" onClick={() => setMeds([...meds, { drug_name: "", dose: "", frequency: "", duration_days: null }])}>+ Add medication</Button>
          </div>

          <label className="block space-y-1"><span>Summary / notes</span>
            <textarea className={input} rows={2} value={form.summary} onChange={(e) => setForm({ ...form, summary: e.target.value })} />
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={form.is_human_trial} onChange={(e) => setForm({ ...form, is_human_trial: e.target.checked })} />
            Part of a human trial (record is kept with no end date)
          </label>
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => setStep(2)}>Back</Button>
            <Button disabled={!form.disease_name.trim() || !icdOk || !medsOk || saving} onClick={save}>{saving ? "Saving…" : "Save diagnosis"}</Button>
          </div>
        </section>
      )}

      {/* 5. evidence */}
      {step === 4 && diagnosis && (
        <section className="space-y-4 rounded-lg border p-4 text-sm">
          <h2 className="font-medium">Evidence (video clips or photos)</h2>
          {consent.recording ? (
            <label
              className={`flex cursor-pointer flex-col items-center gap-1 rounded-lg border-2 border-dashed p-8 text-center hover:bg-neutral-50 ${uploading ? "opacity-50" : ""}`}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) upload(f); }}
            >
              <span className="text-2xl">⬆️</span>
              <span>{uploading ? "Uploading and fingerprinting…" : "Drop a video or photo here, or click to choose"}</span>
              <span className="text-xs text-muted-foreground">Images or videos, up to {MAX_MB} MB. Stored encrypted; a SHA-256 fingerprint is saved.</span>
              <input type="file" accept="image/*,video/*" className="hidden" disabled={uploading} onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
            </label>
          ) : (
            <div className="rounded-lg border-2 border-dashed border-red-200 bg-red-50 p-6 text-center text-red-800">
              🔒 Upload blocked: the patient has not consented to recording. Go back to step 3 to record consent first.
            </div>
          )}
          {uploads.map((f) => (
            <div key={f.evidence_id} className="flex flex-wrap items-center gap-2 rounded-md border p-2">
              <span>{f.file_type === "video" ? "🎬" : "🖼️"} {f.file_type} · {(f.size_bytes / 1_000_000).toFixed(2)} MB</span>
              <StatusBadge value="ok" label="integrity ok" />
              <span className="break-all font-mono text-xs text-muted-foreground">sha256 {f.sha256}</span>
            </div>
          ))}
          <div className="flex gap-2">
            {!consent.recording && <Button variant="outline" onClick={() => setStep(2)}>Back to consent</Button>}
            <Button onClick={() => setStep(5)}>{uploads.length ? "Finish" : "Finish without evidence"}</Button>
          </div>
        </section>
      )}

      {/* 6. done */}
      {step === 5 && diagnosis && (
        <section className="space-y-4 rounded-lg border p-4 text-sm">
          <h2 className="text-lg font-semibold">Medical record #{diagnosis.diagnosis_id} saved ✅</h2>
          <p>
            {form.disease_name}{form.icd10_code && ` (${form.icd10_code.toUpperCase()})`} · {uploads.length} evidence file(s) ·{" "}
            {signedAt ? (
              <><StatusBadge value="ok" label="✓ signed" /> Signed at {new Date(signedAt).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Taipei" })}. The record is now locked; later changes go through status updates.</>
            ) : (
              <><StatusBadge value="unsigned" /> Sign within 24 hours, or it will be flagged.</>
            )}
          </p>
          <div className="flex gap-2">
            {!signedAt && <Button onClick={sign} disabled={signing}>{signing ? "Signing…" : "✍️ Sign now"}</Button>}
            <Button variant="outline" nativeButton={false} render={<Link href={`/doctor/patients?patient=${diagnosis.patient_id}&appointment=${diagnosis.appointment_id ?? ""}&record=${diagnosis.diagnosis_id}`} />}>Open patient records</Button>
            <Button variant="ghost" onClick={() => setStep(0)}>Start another</Button>
          </div>
        </section>
      )}
    </div>
  );
}

function ConsentRow({ type, active, patient, onRecord, remote }: {
  type: ConsentType; active: boolean; patient: PatientRead; remote: boolean;
  onRecord: (t: ConsentType, name: string, rel: "self" | "guardian" | "agent", method: "e_signature" | "checkbox" | "verbal_recorded" | "paper_scanned", proof: string) => void;
}) {
  const minor = age(patient.birth_date) < 18;
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(minor && patient.guardian_name ? patient.guardian_name : patient.full_name);
  const [rel, setRel] = useState<"self" | "guardian" | "agent">(minor ? "guardian" : "self");
  const [method, setMethod] = useState<"e_signature" | "checkbox" | "verbal_recorded" | "paper_scanned">("verbal_recorded");
  const what = {
    diagnosis: remote ? "Telemedicine consent (required before a remote diagnosis)" : "Diagnosis consent (covered by the hospital's normal consent)",
    recording: "Recording video / photos (needed for evidence)",
    sharing: "Sharing with other providers (not used yet)",
  }[type];
  // RD-006: what was agreed and how; the backend stores it and never returns it.
  const proofHint = {
    verbal_recorded: "e.g. the time in the recording when they said yes",
    checkbox: "the exact text they ticked",
    e_signature: "the signature reference",
    paper_scanned: "the scan's file name or number",
  }[method];
  const [proof, setProof] = useState("");
  const fullText = CONSENT_TEXTS[type].text;
  const proofText = proof.trim()
    ? `${proof.trim()}\n\nText agreed to:\n${fullText}`
    : `${name.trim()} (${rel}) agreed to the following text:\n${fullText}`;
  // In person, no separate diagnosis consent is needed (v3 rules table).
  if (type === "diagnosis" && !remote && !active)
    return <div className="flex items-center justify-between rounded-md border p-3"><span>{what}</span><StatusBadge value="ok" label="✓ not needed separately" /></div>;

  return (
    <div className="rounded-md border p-3">
      <div className="flex items-center justify-between">
        <span>{what}</span>
        {active ? <StatusBadge value="ok" label="✓ consent given" /> : <span className="flex items-center gap-2"><StatusBadge value="missing" label="no consent" />
          {type !== "sharing" && <Button size="sm" variant="outline" onClick={() => setOpen(!open)}>Record consent</Button>}</span>}
      </div>
      {open && !active && (
        <div className="mt-3 grid grid-cols-3 gap-2">
          <input className={input} value={name} onChange={(e) => setName(e.target.value)} placeholder="Given by" />
          <select className={input} value={rel} onChange={(e) => setRel(e.target.value as typeof rel)}>
            <option value="self">Patient themself</option><option value="guardian">Guardian</option><option value="agent">Agent</option>
          </select>
          <select className={input} value={method} onChange={(e) => setMethod(e.target.value as typeof method)}>
            <option value="verbal_recorded">Said yes on video</option><option value="checkbox">Ticked a box</option>
            <option value="e_signature">E-signature</option><option value="paper_scanned">Signed paper (scanned)</option>
          </select>
          <details className="col-span-3 rounded-md border bg-[var(--muted)] p-2 text-xs">
            <summary className="cursor-pointer font-medium">Consent text to read to the patient ({CONSENT_TEXTS[type].title})</summary>
            <div className="mt-2 max-h-60 overflow-auto whitespace-pre-line leading-relaxed">{fullText}</div>
          </details>
          <input className={`${input} col-span-3`} value={proof} onChange={(e) => setProof(e.target.value)} placeholder={`Proof: ${proofHint} (optional; the consent text is saved either way)`} />
          <Button size="sm" className="col-span-3" disabled={!name.trim()} onClick={() => { onRecord(type, name, rel, method, proofText); setOpen(false); }}>Save consent</Button>
        </div>
      )}
    </div>
  );
}
