"use client";
// A patient's diagnoses in time order with doctor, treatment, evidence files and who viewed each file.
// RD-001 (doctor view), RD-007 (patient's own view), RD-005 (status history), RD-009 (access log),
// DM-001 (retention date), DM-005 (unsigned / overdue), DM-010 (integrity).
import { useSpecialtyName } from "@/lib/visit-extras";
import { useState } from "react";
import { toast } from "sonner";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { careColor, careLabel } from "@/lib/modality";
import type { AccessLogRead, DiagnosisTimelineEntry, EvidenceFileWithViewers, StatusChangeRead } from "@/lib/types";

// Always show times in Taipei time (SY-004), whatever offset the ISO string carries.
const fmt = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Taipei", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
const dt = (iso: string) => fmt.format(new Date(iso));
const mb = (bytes: number) => `${(bytes / 1_000_000).toFixed(1)} MB`;
const isOverdue = (d: DiagnosisTimelineEntry) => !d.is_signed && Date.now() - new Date(d.created_at).getTime() > 24 * 3600 * 1000;

export function DiagnosisTimelineView({
  diagnoses, mode, onChanged,
  patientName, expandId,
}: {
  diagnoses: DiagnosisTimelineEntry[]; mode: "doctor" | "patient"; onChanged: () => void;
  patientName?: string; // shown on every card so a record can be identified (and confirmed before deletion)
  expandId?: number | null; // open this record's details straight away (e.g. after a search)
}) {
  if (!diagnoses.length) return <p className="text-sm text-muted-foreground">No medical records match these filters.</p>;
  return (
    <ol className="relative space-y-6 border-l-2 border-neutral-200 pl-6">
      {/* Newest first (the backend sends them oldest first). */}
      {[...diagnoses].sort((a, b) => new Date(b.diagnosed_at).getTime() - new Date(a.diagnosed_at).getTime()).map((d) => (
        <li key={d.diagnosis_id} className="relative">
          <span className="absolute -left-[33px] top-5 size-4 rounded-full border-2 border-white" style={{ background: careColor(d.modality) }} />
          <DiagnosisCard key={`${d.diagnosis_id}-${expandId === d.diagnosis_id}`} d={d} mode={mode} onChanged={onChanged} patientName={patientName} startOpen={expandId === d.diagnosis_id} />
        </li>
      ))}
    </ol>
  );
}

function DiagnosisCard({ d, mode, onChanged, patientName, startOpen }: {
  d: DiagnosisTimelineEntry; mode: "doctor" | "patient"; onChanged: () => void; patientName?: string; startOpen?: boolean;
}) {
  const [open, setOpen] = useState(!!startOpen);
  const dept = useSpecialtyName();
  const [tab, setTab] = useState<"none" | "history" | "access">("none");
  const [history, setHistory] = useState<StatusChangeRead[]>([]);
  const [logs, setLogs] = useState<AccessLogRead[]>([]);
  const [busy, setBusy] = useState(false);
  const isDoctor = mode === "doctor";

  const openTab = async (t: "history" | "access") => {
    if (tab === t) return setTab("none");
    if (t === "history") setHistory(await api.listStatusChanges(d.diagnosis_id));
    else setLogs((await api.listAccessLogs({ diagnosis_id: d.diagnosis_id })).items);
    setTab(t);
  };

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try {
      await fn();
      toast.success(ok);
      onChanged();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3 rounded-lg border bg-white p-4">
      {/* identity row: record ID, patient ID and name (used to find and confirm records) */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <span className="rounded bg-[var(--muted)] px-1.5 py-0.5 font-mono">Medical record #{d.diagnosis_id}</span>
        {d.appointment_id && <span className="rounded bg-[var(--muted)] px-1.5 py-0.5 font-mono">Appt #{d.appointment_id}</span>}
        <span className={d.is_signed ? "text-[var(--success)]" : "text-[var(--warning)]"}>{d.is_signed ? "✅ signed" : "✍️ not signed yet"}</span>
        <span className="rounded bg-[var(--muted)] px-1.5 py-0.5 font-mono">Patient #{d.patient_id}</span>
        {patientName && <span className="font-medium">{patientName}</span>}
        <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
          className="ml-auto rounded-md px-2 py-1 text-sm font-medium text-[var(--brand-primary)] hover:bg-[var(--brand-primary-soft)]">
          {open ? "Hide details ▴" : "Show details ▾"}
        </button>
      </div>

      {/* header */}
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-muted-foreground">{dt(d.diagnosed_at)}</span>
        <span className="text-sm">{careLabel(d.modality)}</span>
        {d.video_link && <a href={d.video_link} target="_blank" rel="noreferrer" className="text-xs text-[var(--info)] underline">📹 video call link</a>}
        <StatusBadge value={d.status} />
        {!d.is_signed && <StatusBadge value={isOverdue(d) ? "mismatch" : "unsigned"} label={isOverdue(d) ? "unsigned · over 24 h" : "unsigned"} />}
        {d.is_signed && d.signature_type === "institutional" && <StatusBadge value="unsigned" label="institutional signature" />}
        {d.is_human_trial && <StatusBadge value="stale" label="human trial" />}
        <span className="ml-auto text-xs text-muted-foreground">
          {d.retention_until ? `Retained until ${d.retention_until}` : "Kept indefinitely (trial)"}
        </span>
      </div>

      {/* body */}
      <div>
        <div className="text-lg font-semibold">
          {d.disease_name} {d.icd10_code && <span className="font-mono text-sm text-muted-foreground">{d.icd10_code}</span>}
        </div>
        <div className="text-sm text-muted-foreground">{d.doctor.full_name} · {dept(d.doctor.specialty_code)} · identity: {d.identity_check_method}</div>
      </div>
      {open && (<>
      <dl className="grid grid-cols-[110px_1fr] gap-x-3 gap-y-1 text-sm">
        {d.symptoms && <><dt className="text-muted-foreground">Symptoms</dt><dd>{d.symptoms}</dd></>}
        {d.treatment && <><dt className="text-muted-foreground">Treatment</dt><dd>{d.treatment}</dd></>}
        {(d.medications?.length ?? 0) > 0 && (
          <>
            <dt className="text-muted-foreground">Medication</dt>
            <dd>{d.medications?.map((m) => <div key={m.medication_id}>💊 {m.drug_name} {m.dose} · {m.frequency}{m.duration_days ? ` · ${m.duration_days} days` : ""}</div>)}</dd>
          </>
        )}
      </dl>

      {/* evidence */}
      {d.evidence_files.length > 0 && (
        <div className="space-y-2">
          <div className="text-sm font-medium">Evidence files</div>
          {d.evidence_files.map((f) => <EvidenceRow key={f.evidence_id} f={f} isDoctor={isDoctor} />)}
        </div>
      )}

      {/* actions */}
      <div className="flex flex-wrap gap-2 border-t pt-3">
        {isDoctor && !d.is_signed && (
          <Button size="sm" disabled={busy} onClick={() => run(() => api.signDiagnosis(d.diagnosis_id), "Record signed")}>✍️ Sign now</Button>
        )}
        {isDoctor && (
          <Button size="sm" variant="outline" disabled={busy}
            onClick={() => {
              const next = d.status === "current" ? "past" : "current";
              const note = window.prompt(`Change status to "${next}". Optional note:`) ?? undefined;
              run(() => api.changeDiagnosisStatus(d.diagnosis_id, next, note), `Status changed to ${next}`);
            }}>
            Mark as {d.status === "current" ? "past" : "current"}
          </Button>
        )}
        <Button size="sm" variant="ghost" onClick={() => openTab("history")}>Status history</Button>
        {isDoctor && <Button size="sm" variant="ghost" onClick={() => openTab("access")}>📄 Who opened this record</Button>}
      </div>

      {tab === "history" && (
        <ul className="space-y-1 rounded-md bg-neutral-50 p-3 text-sm">
          {history.length === 0 && <li className="text-muted-foreground">No status changes yet.</li>}
          {history.map((h) => (
            <li key={h.update_id}>{dt(h.changed_at)} · {h.previous_status} → <b>{h.new_status}</b> · user #{h.updated_by}{h.notes && ` · “${h.notes}”`}</li>
          ))}
        </ul>
      )}
      {tab === "access" && (
        <div className="space-y-1">
        <p className="text-xs text-muted-foreground">Every read of this diagnosis record, including blocked attempts. Opening this page counts as a read. File views are listed with each file above.</p>
        <table className="w-full rounded-md bg-neutral-50 text-sm">
          <thead className="text-left text-muted-foreground"><tr><th className="p-2">When</th><th>Who</th><th>Action</th><th>Result</th></tr></thead>
          <tbody>
            {logs.map((l) => (
              <tr key={l.log_id} className="border-t">
                <td className="p-2">{dt(l.accessed_at)}</td>
                <td>{l.user ? `${l.user.username} (${l.user.role})` : "unknown"}</td>
                <td>{l.action}</td>
                <td>{l.outcome === "denied" ? <span className="font-medium text-red-600">denied</span> : "allowed"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}
      </>)}
    </div>
  );
}

function EvidenceRow({ f, isDoctor }: { f: EvidenceFileWithViewers; isDoctor: boolean }) {
  const [viewers, setViewers] = useState(f.viewers);
  const [integrity, setIntegrity] = useState({ status: f.integrity_status, at: f.last_verified_at });

  const open = async () => {
    try {
      const blob = await api.openEvidence(f.evidence_id);
      if (blob) window.open(URL.createObjectURL(blob), "_blank");
      else toast.info("Mock mode: no real file. In the real system this opens the file and writes an access-log row.");
      // the backend logs every view; show it right away
      setViewers((v) => [{ user: { user_id: 0, username: "you", role: isDoctor ? "doctor" : "patient" }, action: "view", accessed_at: new Date().toISOString() }, ...v]);
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const verify = async () => {
    try {
      const r = await api.checkIntegrity(f.evidence_id);
      setIntegrity({ status: r.integrity_status, at: r.verified_at });
      if (r.integrity_status === "ok") toast.success("File unchanged: SHA-256 matches");
      else toast.error(`Integrity problem: ${r.integrity_status}`);
    } catch (e) {
      // The demo data's files were encrypted on another server; this backend has no key or copy for them.
      const msg = (e as Error).message;
      toast.error(/key|not found|no such file|missing/i.test(msg)
        ? "Can't check this file on this server: its stored copy or encryption key isn't here."
        : msg);
    }
  };

  return (
    <div className="rounded-md border p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span>{f.file_type === "video" ? "🎬" : "🖼️"} {f.file_type} · {mb(f.size_bytes)}</span>
        <span className="text-muted-foreground">captured {dt(f.captured_at)}</span>
        <StatusBadge value={integrity.status} label={integrity.status === "ok" ? "integrity ok" : `integrity ${integrity.status}`} />
        <span className="font-mono text-xs text-muted-foreground" title={f.sha256}>sha256 {f.sha256.slice(0, 10)}…</span>
        <div className="ml-auto flex gap-2">
          {isDoctor && <Button size="sm" variant="ghost" onClick={verify}>Verify</Button>}
          <Button size="sm" variant="outline" onClick={open}>Open</Button>
        </div>
      </div>
      <div className="mt-3">
        <div className="mb-1 text-xs font-medium text-muted-foreground">
          🎬 Who opened this {f.file_type} ({viewers.length}){integrity.at && <span className="font-normal"> · last verified {dt(integrity.at)}</span>}
        </div>
        {viewers.length === 0 ? (
          <div className="text-xs text-muted-foreground">Nobody yet</div>
        ) : (
          <ul className="space-y-0.5 text-xs">
            {viewers.map((v, i) => (
              <li key={i} className={`flex gap-2 rounded px-1.5 py-0.5 ${v.user.username === "you" ? "bg-yellow-100 font-medium" : ""}`}>
                <span className="w-32 text-muted-foreground">{dt(v.accessed_at)}</span>
                <span className="w-40">{v.user.username} ({v.user.role})</span>
                <span>{v.action}</span>
                {v.user.username === "you" && <span className="text-amber-700">← just now</span>}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
