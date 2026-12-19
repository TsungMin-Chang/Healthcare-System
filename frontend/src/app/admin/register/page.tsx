"use client";
// A. Register a new patient (PAT-001). The privacy notice comes first and its version is stored (DM-008).
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { MapPicker } from "@/components/map";
import { NoticeText, latestNotice } from "@/components/privacy-notice";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import type { PatientRead, PrivacyNoticeRead } from "@/lib/types";

const input = "w-full rounded-md border px-2 py-1.5 text-sm";
const age = (birth: string) => (birth ? Math.floor((Date.now() - new Date(birth).getTime()) / (365.25 * 24 * 3600 * 1000)) : NaN);
const empty = {
  full_name: "", birth_date: "", phone: "", email: "", national_id: "",
  emergency_contact_name: "", emergency_contact_phone: "", guardian_name: "", guardian_phone: "",
  address: "", username: "", password: "",
};

export default function RegisterPatientPage() {
  const [notice, setNotice] = useState<PrivacyNoticeRead | null>(null);
  const [ack, setAck] = useState(false);
  const [read, setRead] = useState(false);
  const [f, setF] = useState(empty);
  const [point, setPoint] = useState<[number, number] | null>(null);
  const [saving, setSaving] = useState(false);
  const [created, setCreated] = useState<PatientRead | null>(null);

  useEffect(() => {
    api.listPrivacyNotices().then((n) => setNotice(latestNotice(n))).catch((e) => toast.error(e.message));
  }, []);

  const set = (k: keyof typeof empty) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  const minor = age(f.birth_date) < 18;
  const missing = [
    !f.full_name.trim() && "full name",
    !f.birth_date && "birth date",
    !f.phone.trim() && "phone",
    !/^\S+@\S+\.\S+$/.test(f.email.trim()) && "a valid email",
    !f.national_id.trim() && "national ID",
    !f.emergency_contact_name.trim() && "emergency contact",
    !f.emergency_contact_phone.trim() && "emergency contact phone",
    !f.address.trim() && "home address",
    !point && "home location on the map",
    minor && !f.guardian_name.trim() && "guardian (patient is under 18)",
    minor && !f.guardian_phone.trim() && "guardian phone",
    !!f.username !== !!f.password && "both username and password (or neither)",
  ].filter(Boolean) as string[];

  const save = async () => {
    if (!notice) return;
    setSaving(true);
    try {
      const p = await api.createPatient({
        full_name: f.full_name.trim(), birth_date: f.birth_date,
        phone: f.phone || null, email: f.email || null, national_id: f.national_id || null,
        emergency_contact_name: f.emergency_contact_name || null, emergency_contact_phone: f.emergency_contact_phone || null,
        guardian_name: f.guardian_name || null, guardian_phone: f.guardian_phone || null,
        privacy_notice_version: notice.notice_version,
        home_location: { address: f.address || null, location_type: "home", geometry: { type: "Point", coordinates: point! } },
        account: f.username ? { username: f.username, password: f.password } : null,
      });
      setCreated(p);
      toast.success(`Patient #${p.patient_id} registered`);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  if (created)
    return (
      <div className="max-w-xl space-y-4">
        <h1 className="text-2xl font-semibold">Patient registered ✅</h1>
        <div className="space-y-1 rounded-lg border p-4 text-sm">
          <div><b>Patient</b> #{created.patient_id} {created.full_name}</div>
          <div><b>Born</b> {created.birth_date}{created.guardian_name && ` · guardian ${created.guardian_name}`}</div>
          <div><b>Home</b> {created.primary_location?.location.address ?? "picked on the map"}</div>
          <div><b>National ID</b> {created.has_national_id ? "stored as a fingerprint only" : "not given"}</div>
          <div><b>Privacy notice</b> read and accepted</div>
        </div>
        <Button onClick={() => { setCreated(null); setF(empty); setPoint(null); setAck(false); setRead(false); }}>Register another patient</Button>
      </div>
    );

  return (
    <div className="max-w-3xl space-y-6">
      <h1 className="text-2xl font-semibold">Register a patient</h1>

      {/* Step 1: privacy notice (DM-008), the full text from the database; Accept after reading to the end */}
      <section className="space-y-3 rounded-lg border p-4">
        <h2 className="font-medium">1. Privacy notice {ack && <span className="font-normal text-[var(--success)]">· ✓ accepted</span>}</h2>
        {ack ? (
          <p className="text-sm text-muted-foreground">The patient (or guardian) has read and accepted the privacy notice.{" "}
            <button type="button" className="underline" onClick={() => setAck(false)}>Show it again</button></p>
        ) : notice ? (
          <>
            <p className="text-sm text-muted-foreground">Ask the patient (or guardian) to read the notice to the end.</p>
            <NoticeText notice={notice} onRead={() => setRead(true)} />
            <div className="flex items-center gap-3">
              <Button disabled={!read} onClick={() => setAck(true)}>Accept</Button>
              {!read && <span className="text-xs text-muted-foreground">Scroll to the end to enable Accept.</span>}
            </div>
          </>
        ) : <p className="text-sm text-muted-foreground">Loading…</p>}
      </section>

      {/* Step 2: details, only after the notice (DM-008: notice before collecting data) */}
      <fieldset disabled={!ack} className={`space-y-4 rounded-lg border p-4 ${ack ? "" : "opacity-50"}`}>
        <h2 className="font-medium">2. Patient details {!ack && <span className="text-sm font-normal text-muted-foreground">· accept the notice first</span>} <span className="text-sm font-normal text-muted-foreground">· * required</span></h2>
        <div className="grid grid-cols-2 gap-3 text-sm">
          <label className="space-y-1"><span>Full name *</span><input className={input} value={f.full_name} onChange={set("full_name")} /></label>
          <label className="space-y-1"><span>Birth date *</span><input type="date" className={input} value={f.birth_date} onChange={set("birth_date")} /></label>
          <label className="space-y-1"><span>Phone *</span><input className={input} value={f.phone} onChange={set("phone")} /></label>
          <label className="space-y-1"><span>Email *</span><input type="email" className={input} value={f.email} onChange={set("email")} /></label>
          <label className="col-span-2 space-y-1"><span>National ID *</span><input className={input} value={f.national_id} onChange={set("national_id")} />
            <span className="text-xs text-muted-foreground">Stored only as a fingerprint (hash), never as the number itself.</span></label>
          <label className="space-y-1"><span>Emergency contact *</span><input className={input} value={f.emergency_contact_name} onChange={set("emergency_contact_name")} /></label>
          <label className="space-y-1"><span>Emergency contact phone *</span><input className={input} value={f.emergency_contact_phone} onChange={set("emergency_contact_phone")} /></label>
          <label className="space-y-1"><span>Guardian {minor && "*"}</span><input className={input} value={f.guardian_name} onChange={set("guardian_name")} /></label>
          <label className="space-y-1"><span>Guardian phone {minor && "*"}</span><input className={input} value={f.guardian_phone} onChange={set("guardian_phone")} /></label>
          {minor && <p className="col-span-2 text-xs text-[var(--warning)]">Under 18: a guardian is required, and records are kept until 7 years after the patient turns 18.</p>}
        </div>

        <div className="space-y-2 text-sm">
          <span className="font-medium">Home address and location *</span>
          <input className={input} placeholder="Address, e.g. No. 12, Guangfu Rd. Sec. 2, East Dist." value={f.address} onChange={set("address")} />
          <p className="text-xs text-muted-foreground">Click the map on the patient&apos;s home. Home visits and coverage checks use this point.</p>
          <MapPicker value={point} onPick={(lon, lat) => setPoint([Math.round(lon * 1e5) / 1e5, Math.round(lat * 1e5) / 1e5])} />
          {point && <p className="text-xs text-muted-foreground">Picked: {point[1]}, {point[0]}</p>}
        </div>

        <div className="grid grid-cols-2 gap-3 text-sm">
          <p className="col-span-2 font-medium">Login account (optional)</p>
          <label className="space-y-1"><span>Username</span><input className={input} value={f.username} onChange={set("username")} autoComplete="off" /></label>
          <label className="space-y-1"><span>Temporary password</span><input type="password" className={input} value={f.password} onChange={set("password")} autoComplete="new-password" /></label>
        </div>

        {missing.length > 0 && <p className="text-sm text-muted-foreground">Still needed: {missing.join(", ")}.</p>}
        <Button disabled={!ack || missing.length > 0 || saving} onClick={save}>{saving ? "Saving…" : "Register patient"}</Button>
      </fieldset>
    </div>
  );
}
