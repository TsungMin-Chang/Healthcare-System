"use client";
// B. Patient: my records (RD-007), my consents (RD-006) and symptom photos/videos for an upcoming visit (RD-008).
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ShowGraph } from "@/components/graph/show-graph";
import { useAuth } from "@/components/layout/role-provider";
import { DiagnosisTimelineView } from "@/components/records/diagnosis-timeline";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { careLabel, isRemote } from "@/lib/modality";
import { CONSENT_TEXTS } from "@/lib/consents";
import { NoticeText } from "@/components/privacy-notice";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import type { AppointmentRead, ConsentRead, ConsentType, DiagnosisTimeline, EvidenceFileRead } from "@/lib/types";
import { fmtDate, fmtTime } from "@/lib/time";

const TABS = [
  { id: "records", label: "📄 My records" },
  { id: "consents", label: "✅ My consents" },
  { id: "upload", label: "⬆️ Send photos to my doctor" },
] as const;
type Tab = (typeof TABS)[number]["id"];

const fmt = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Taipei", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
const dt = (iso: string) => fmt.format(new Date(iso));

export default function MyRecordsPage() {
  const { user } = useAuth();
  const patientId = user?.patient_id ?? 1;
  const [tab, setTab] = useState<Tab>("records");
  // Links can open a tab directly, e.g. /patient/records?tab=consents (from Book a visit).
  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get("tab");
    // eslint-disable-next-line react-hooks/set-state-in-effect -- read the URL once, after mount
    if (t && TABS.some((x) => x.id === t)) setTab(t as Tab);
  }, []);
  const [data, setData] = useState<DiagnosisTimeline | null>(null);
  const [consents, setConsents] = useState<ConsentRead[]>([]);

  const load = useCallback(() => {
    api.getDiagnosisTimeline(patientId).then(setData).catch((e) => toast.error(e.message));
  }, [patientId]);
  const loadConsents = useCallback(() => {
    api.listConsents(patientId).then(setConsents).catch((e) => toast.error(e.message));
  }, [patientId]);

  useEffect(() => {
    load();
    loadConsents();
  }, [load, loadConsents]);

  const recordingOk = consents.some((c) => c.consent_type === "recording" && c.is_active);

  return (
    <div className="max-w-4xl space-y-5">
      <h1 className="text-2xl font-semibold">My records</h1>
      <div className="flex flex-wrap gap-2 border-b pb-2">
        {TABS.map((t) => (
          <Button key={t.id} size="sm" variant={tab === t.id ? "default" : "ghost"} onClick={() => setTab(t.id)}>{t.label}</Button>
        ))}
      </div>

      {tab === "records" && (
        <>
          <p className="text-sm text-muted-foreground">Your diagnoses, medication and files. You can see who has opened your files.</p>
          <ShowGraph type="patient" id={patientId} label="Show my connections" />
          {data && <DiagnosisTimelineView diagnoses={data.diagnoses} mode="patient" onChanged={load} />}
        </>
      )}

      {tab === "consents" && <Consents patientId={patientId} consents={consents} reload={loadConsents} defaultName={user?.username ?? ""} />}

      {tab === "upload" && <Upload patientId={patientId} recordingOk={recordingOk} goToConsents={() => setTab("consents")} />}
    </div>
  );
}

// ---------- RD-006: give or withdraw consent, per scope ----------
// Title, summary and full text come from lib/consents.ts (Tria's texts); the full text is saved as proof.
const SCOPES: { type: ConsentType; title: string; what: string; purpose: string }[] = [
  { type: "diagnosis", title: CONSENT_TEXTS.diagnosis.title, what: CONSENT_TEXTS.diagnosis.summary, purpose: "clinical_record" },
  { type: "recording", title: CONSENT_TEXTS.recording.title, what: CONSENT_TEXTS.recording.summary, purpose: "recording" },
  { type: "sharing", title: CONSENT_TEXTS.sharing.title, what: CONSENT_TEXTS.sharing.summary, purpose: "sharing" },
];

function Consents({ patientId, consents, reload, defaultName }: { patientId: number; consents: ConsentRead[]; reload: () => void; defaultName: string }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [name, setName] = useState(defaultName);
  const [rel, setRel] = useState<"self" | "guardian" | "agent">("self");
  const [reading, setReading] = useState<(typeof SCOPES)[number] | null>(null); // consent shown in full before agreeing
  const [readToEnd, setReadToEnd] = useState(false);

  const act = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try {
      await fn();
      toast.success(ok);
      reload();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3 rounded-lg border bg-[var(--muted)] p-3 text-sm">
        <label className="space-y-1">
          <div className="font-medium">Consent given by</div>
          <input className="rounded-md border bg-white px-2 py-1.5" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="space-y-1">
          <div className="font-medium">Relationship</div>
          <select className="rounded-md border bg-white px-2 py-1.5" value={rel} onChange={(e) => setRel(e.target.value as typeof rel)}>
            <option value="self">Myself</option><option value="guardian">Guardian</option><option value="agent">Agent</option>
          </select>
        </label>
      </div>

      <Dialog open={!!reading} onOpenChange={(o) => { if (!o) setReading(null); }}>
        <DialogContent className="sm:max-w-2xl">
          {reading && (
            <>
              <DialogHeader>
                <DialogTitle>{reading.title} consent</DialogTitle>
                <DialogDescription>Please read the whole text. &ldquo;I agree&rdquo; works once you reach the end.</DialogDescription>
              </DialogHeader>
              <NoticeText notice={{ body: CONSENT_TEXTS[reading.type].text }} onRead={() => setReadToEnd(true)} className="max-h-[50vh]" />
              <DialogFooter>
                <Button variant="outline" onClick={() => setReading(null)}>Not now</Button>
                <Button disabled={!readToEnd || busy !== null} onClick={() => {
                  const sc = reading;
                  setReading(null);
                  act(sc.type, () => api.giveConsent(patientId, {
                    consent_type: sc.type, purpose_code: sc.purpose, appointment_id: null, given_by_name: name.trim(), relationship: rel, method: "checkbox",
                    proof: CONSENT_TEXTS[sc.type].text, // RD-006: the exact text agreed to
                  }), "Consent given");
                }}>I agree</Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      {SCOPES.map((sc) => {
        const active = consents.find((c) => c.consent_type === sc.type && c.is_active);
        const history = consents.filter((c) => c.consent_type === sc.type);
        return (
          <div key={sc.type} className="space-y-2 rounded-lg border p-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="font-medium">{sc.title}</div>
                <div className="text-muted-foreground">{sc.what}</div>
              </div>
              {active ? (
                <div className="flex items-center gap-2">
                  <StatusBadge value="ok" label="✓ given" />
                  <Button size="sm" variant="outline" disabled={busy !== null}
                    onClick={() => {
                      if (!window.confirm(`Withdraw your ${sc.title.toLowerCase()} consent?\n\nThis stops future ${sc.type === "diagnosis" ? "remote diagnoses" : sc.type}. Records the law requires us to keep are not deleted.`)) return;
                      act(sc.type, () => api.withdrawConsent(patientId, active.consent_id), "Consent withdrawn");
                    }}>Withdraw</Button>
                </div>
              ) : (
                <div className="flex items-center gap-2">
                  <StatusBadge value="missing" label="not given" />
                  <Button size="sm" disabled={busy !== null || !name.trim()} onClick={() => { setReading(sc); setReadToEnd(false); }}>Read and give consent</Button>
                </div>
              )}
            </div>
            {history.length > 0 && (
              <ul className="space-y-0.5 text-xs text-muted-foreground">
                {history.map((c) => (
                  <li key={c.consent_id}>
                    Given {dt(c.given_at)} by {c.given_by_name} ({c.relationship}, {c.method.replace("_", " ")})
                    {c.withdrawn_at && <span className="text-[var(--danger)]"> · withdrawn {dt(c.withdrawn_at)}</span>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        );
      })}
    </div>
  );
}

// ---------- RD-008: patient uploads photos/videos before a visit ----------
const MAX_MB = 200;

function Upload({ patientId, recordingOk, goToConsents }: { patientId: number; recordingOk: boolean; goToConsents: () => void }) {
  const [appts, setAppts] = useState<AppointmentRead[]>([]);
  const [apptId, setApptId] = useState<number | null>(null);
  const [files, setFiles] = useState<EvidenceFileRead[]>([]);
  const [uploading, setUploading] = useState(false);

  useEffect(() => {
    // Only visits that can take files: video (remote), not cancelled or rescheduled, not over yet.
    api.listAppointments({ patient_id: patientId, limit: 200 }).then((p) => {
      const now = Date.now();
      const open = p.items
        .filter((a) => isRemote(a.modality) && (a.status === "requested" || a.status === "confirmed") && new Date(a.scheduled_end).getTime() > now)
        .sort((x, y) => x.scheduled_start.localeCompare(y.scheduled_start));
      setAppts(open);
      if (open[0]) setApptId(open[0].appointment_id);
    }).catch((e) => toast.error(e.message));
  }, [patientId]);

  useEffect(() => {
    if (apptId) api.listAppointmentEvidence(apptId).then(setFiles).catch(() => setFiles([]));
  }, [apptId]);

  const upload = async (file: File) => {
    if (!apptId) return;
    if (!/^(image|video)\//.test(file.type)) return toast.error("Only photos and videos can be sent.");
    if (file.size > MAX_MB * 1_000_000) return toast.error(`File is larger than ${MAX_MB} MB.`);
    setUploading(true);
    try {
      const f = await api.uploadAppointmentEvidence(apptId, file, file.type.startsWith("video") ? "video" : "image", new Date().toISOString());
      setFiles((x) => [...x, f]);
      toast.success(`${file.name} sent to your doctor`);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setUploading(false);
    }
  };

  if (!appts.length) return <p className="text-sm text-muted-foreground">You have no upcoming video (remote) visits. Photos can only be sent for those: book one under Book a visit.</p>;

  return (
    <div className="space-y-4 text-sm">
      <p className="text-muted-foreground">Send photos or short videos of your symptoms before an appointment, so the doctor can prepare.</p>
      <label className="block space-y-1">
        <span className="font-medium">For which appointment?</span>
        <select className="w-full rounded-md border px-2 py-1.5" value={apptId ?? ""} onChange={(e) => setApptId(Number(e.target.value))}>
          {appts.map((a) => (
            <option key={a.appointment_id} value={a.appointment_id}>
              {fmtDate(a.scheduled_start)} {fmtTime(a.scheduled_start)} · {careLabel(a.modality)} · {a.doctor.full_name}
            </option>
          ))}
        </select>
      </label>

      {recordingOk ? (
        <label className={`flex cursor-pointer flex-col items-center gap-1 rounded-lg border-2 border-dashed p-8 text-center hover:bg-[var(--muted)] ${uploading ? "opacity-50" : ""}`}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) upload(f); }}>
          <span className="text-2xl">⬆️</span>
          <span>{uploading ? "Sending…" : "Drop a photo or video here, or click to choose"}</span>
          <span className="text-xs text-muted-foreground">Up to {MAX_MB} MB. Stored encrypted; only your care team can open it.</span>
          <input type="file" accept="image/*,video/*" className="hidden" disabled={uploading} onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
        </label>
      ) : (
        <div className="rounded-lg border-2 border-dashed border-[var(--danger-border)] bg-[var(--danger-bg)] p-6 text-center text-[var(--danger)]">
          🔒 Sending photos or videos needs your <b>recording</b> consent.{" "}
          <button className="font-medium underline" onClick={goToConsents}>Give it under My consents</button>
        </div>
      )}

      {files.map((f) => (
        <div key={f.evidence_id} className="flex flex-wrap items-center gap-2 rounded-md border p-2">
          <span>{f.file_type === "video" ? "🎬" : "🖼️"} {f.file_type} · {(f.size_bytes / 1_000_000).toFixed(2)} MB · sent {dt(f.stored_at)}</span>
          <StatusBadge value={f.integrity_status} label={f.integrity_status === "ok" ? "integrity ok" : f.integrity_status} />
        </div>
      ))}
    </div>
  );
}
