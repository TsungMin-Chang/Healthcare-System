"use client";
// Patient: update my details (PAT-001). Contact, emergency contact and guardian; moving home adds a new
// primary location and keeps the old one as history (it is not overwritten).
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { useAuth } from "@/components/layout/role-provider";
import { MapPicker } from "@/components/map";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { fmtDate } from "@/lib/time";
import type { PatientRead } from "@/lib/types";

const input = "w-full rounded-md border px-2 py-1.5 text-sm";
const FIELDS = [
  ["phone", "Phone"], ["email", "Email"], ["emergency_contact_name", "Emergency contact"], ["emergency_contact_phone", "Emergency contact phone"],
  ["guardian_name", "Guardian (for minors)"], ["guardian_phone", "Guardian phone"],
] as const;
type Key = (typeof FIELDS)[number][0];
const age = (birth: string) => Math.floor((Date.now() - new Date(birth).getTime()) / (365.25 * 24 * 3600 * 1000));

export default function MyDetailsPage() {
  const { user } = useAuth();
  const id = user?.patient_id ?? 1;
  const [p, setP] = useState<PatientRead | null>(null);
  const [f, setF] = useState<Record<Key, string>>({ phone: "", email: "", emergency_contact_name: "", emergency_contact_phone: "", guardian_name: "", guardian_phone: "" });
  const [point, setPoint] = useState<[number, number] | null>(null);
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const x = await api.getPatient(id);
      setP(x);
      setF(Object.fromEntries(FIELDS.map(([k]) => [k, (x[k] as string | null) ?? ""])) as Record<Key, string>);
    } catch (e) { toast.error((e as Error).message); }
  }, [id]);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- load on open
  useEffect(() => { load(); }, [load]);

  if (!p) return null;
  const minor = age(p.birth_date) < 18;
  const changed = FIELDS.filter(([k]) => (f[k] || null) !== ((p[k] as string | null) || null)).map(([k]) => k);
  const emailBad = f.email.trim() !== "" && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.email.trim());
  // All contact fields are required (guardian ones only for minors).
  const required = FIELDS.filter(([k]) => !k.startsWith("guardian") || minor);
  const missing = required.filter(([k]) => !f[k].trim()).map(([, label]) => label.replace(" (for minors)", ""));

  async function save() {
    setBusy(true);
    try {
      await api.updatePatient(id, Object.fromEntries(changed.map((k) => [k, f[k].trim() || null])));
      toast.success("Details saved");
      await load();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  }
  async function move() {
    if (!window.confirm("Make this your new home? Home visits will come here from now on.")) return;
    setBusy(true);
    try {
      await api.addPatientLocation(id, { location: { location_type: "home", address: address.trim() || null, geometry: { type: "Point", coordinates: point! } }, label: "Home", is_primary: true });
      toast.success("New home saved. Your old address is kept in your history.");
      setPoint(null); setAddress("");
      await load();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <div className="max-w-3xl space-y-5">
      <div>
        <h1 className="text-2xl font-semibold">My details</h1>
        <p className="text-sm text-muted-foreground">{p.full_name} · born {p.birth_date} · patient #{p.patient_id}. To change your name or birth date, ask the hospital (they need your ID).</p>
      </div>

      <section className="space-y-3 rounded-lg border p-4 text-sm">
        <h2 className="font-semibold">Contact <span className="font-normal text-muted-foreground">· * required</span></h2>
        <div className="grid grid-cols-2 gap-3">
          {FIELDS.map(([k, label]) => (
            <label key={k} className="space-y-1">
              <span>{label}{!k.startsWith("guardian") || minor ? " *" : ""}</span>
              <input className={`${input} ${(k === "email" && emailBad) || (required.some(([r]) => r === k) && !f[k].trim()) ? "border-red-500" : ""}`} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
            </label>
          ))}
        </div>
        {emailBad && <p className="text-xs text-[var(--danger)]">That email doesn&apos;t look right.</p>}
        {missing.length > 0 && <p className="text-xs text-[var(--danger)]">Please fill in: {missing.join(", ")}.{minor && " Patients under 18 need a guardian."}</p>}
        <Button disabled={busy || changed.length === 0 || emailBad || missing.length > 0} onClick={save}>{changed.length ? `Save ${changed.length} change(s)` : "No changes"}</Button>
      </section>

      <section className="space-y-3 rounded-lg border p-4 text-sm">
        <h2 className="font-semibold">Home</h2>
        <p>📍 {p.primary_location?.location.address ?? "Point on the map"} <span className="text-muted-foreground">· since {fmtDate(p.primary_location?.valid_from)}</span></p>
        <div className="font-medium">Moved? Click your new home on the map <span className="font-normal text-muted-foreground">(teal = home now, orange = new)</span></div>
        <MapPicker value={point} onPick={(lon, lat) => setPoint([lon, lat])} height={260}
          current={(p.primary_location?.location.geometry.coordinates as [number, number] | undefined) ?? null} currentLabel="🏠 Home now" />
        <input className={input} value={address} onChange={(e) => setAddress(e.target.value)} placeholder="New address *, e.g. No. 8, Minzu Rd., East Dist." />
        <Button variant="outline" disabled={busy || !point || !address.trim()} onClick={move}>{!point ? "Pick a point first" : !address.trim() ? "Type the address" : "Save new home"}</Button>
      </section>
    </div>
  );
}
