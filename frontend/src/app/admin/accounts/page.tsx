"use client";
// Admin: add new staff (ADM-002) and their login (SY-002) in one form.
// 1. POST /api/doctors or /api/crew-members creates the person, 2. POST /api/users creates their login.
// If step 2 fails (e.g. the username is taken), the person is kept and only the login is retried.
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import type { AreaRead, CrewMemberRead, DoctorRead, Role, UserRead } from "@/lib/types";

const input = "w-full rounded-md border px-2 py-1.5 text-sm";
type Kind = "doctor" | "crew";
const ROLES = [["driver", "Driver"], ["paramedic", "Paramedic"], ["nurse", "Nurse"]] as const;
const emptyForm = { full_name: "", license_no: "", specialty_code: "", area_id: "", role: "", phone: "", email: "", username: "", password: "" };
type Saved = { kind: Kind; id: number; name: string; username?: string };

export default function AccountsPage() {
  const [kind, setKind] = useState<Kind>("doctor");
  const [f, setF] = useState(emptyForm);
  const [specialties, setSpecialties] = useState<api.Specialty[]>([]);
  const [areas, setAreas] = useState<AreaRead[]>([]);
  const [clinic, setClinic] = useState<api.Clinic | null>(null);
  const [doctors, setDoctors] = useState<DoctorRead[]>([]);
  const [crew, setCrew] = useState<CrewMemberRead[]>([]);
  const [users, setUsers] = useState<UserRead[]>([]);
  const [pending, setPending] = useState<Saved | null>(null); // person saved, login still missing
  const [done, setDone] = useState<Saved | null>(null);
  const [busy, setBusy] = useState(false);

  const loadPeople = useCallback(() => {
    api.listDoctors().then((p) => setDoctors(p.items)).catch(() => {});
    api.listCrewMembers().then((p) => setCrew(p.items)).catch(() => {});
    api.listUsers().then((p) => setUsers(p.items)).catch((e) => toast.error(`Couldn't load logins: ${(e as Error).message}`));
  }, []);
  useEffect(() => {
    api.listSpecialties().then(setSpecialties).catch(() => {});
    api.listAreas().then((p) => setAreas(p.items.filter((a) => a.area_type === "practice"))).catch(() => {});
    api.listClinics().then((r) => setClinic((Array.isArray(r) ? r : r.items)[0] ?? null)).catch(() => {});
    loadPeople();
  }, [loadPeople]);

  const set = (k: keyof typeof emptyForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const switchKind = (k: Kind) => { setKind(k); setF(emptyForm); setPending(null); setDone(null); };
  const usernameTaken = users.some((u) => u.username.toLowerCase() === f.username.trim().toLowerCase());

  const missing = [
    !pending && !f.full_name.trim() && "full name",
    !pending && kind === "doctor" && !f.license_no.trim() && "licence number",
    !pending && kind === "doctor" && !f.specialty_code && "specialty",
    !pending && kind === "doctor" && !f.area_id && "area",
    !pending && kind === "crew" && !f.role && "role",
    !pending && !f.phone.trim() && "phone",
    !pending && kind === "doctor" && !/^\S+@\S+\.\S+$/.test(f.email.trim()) && "a valid email",
    f.username.trim().length < 3 && "a username (3+ characters)",
    usernameTaken && "a username nobody uses yet",
    f.password.length < 8 && "a temporary password (8+ characters)",
  ].filter(Boolean) as string[];

  const createLogin = async (who: Saved) => {
    try {
      await api.createUser({
        username: f.username.trim(), password: f.password, role: (who.kind === "doctor" ? "doctor" : "crew") as Role,
        doctor_id: who.kind === "doctor" ? who.id : null, crew_member_id: who.kind === "crew" ? who.id : null, patient_id: null,
      });
      setDone({ ...who, username: f.username.trim() });
      setPending(null);
      setF(emptyForm);
      toast.success(`${who.name} added with the login ${f.username.trim()}`);
    } catch (e) {
      setPending(who);
      toast.error(`${who.name} was saved, but the login wasn't: ${(e as Error).message}`);
    }
  };

  const save = async () => {
    setBusy(true);
    try {
      if (pending) { await createLogin(pending); return; }
      let who: Saved;
      if (kind === "doctor") {
        if (!clinic) throw new Error("The hospital record could not be loaded. Reload the page.");
        const d = await api.createDoctor({
          full_name: f.full_name.trim(), license_no: f.license_no.trim(), specialty_code: f.specialty_code,
          phone: f.phone.trim(), email: f.email.trim(), clinic_id: clinic.clinic_id, practice_area_id: Number(f.area_id),
        });
        who = { kind, id: d.doctor_id, name: d.full_name };
      } else {
        const c = await api.createCrewMember({
          full_name: f.full_name.trim(), role: f.role as CrewMemberRead["role"], license_no: f.license_no.trim() || null, phone: f.phone.trim(),
        });
        who = { kind, id: c.crew_member_id, name: c.full_name };
      }
      await createLogin(who);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); loadPeople(); }
  };

  const rows = kind === "doctor"
    ? doctors.map((d) => ({ id: d.doctor_id, name: d.full_name, detail: d.specialty_code, login: users.find((u) => u.doctor_id === d.doctor_id)?.username }))
    : crew.map((c) => ({ id: c.crew_member_id, name: c.full_name, detail: c.role, login: users.find((u) => u.crew_member_id === c.crew_member_id)?.username }));
  const label = kind === "doctor" ? "doctor" : "crew member";

  return (
    <div className="grid max-w-6xl grid-cols-1 gap-6 lg:grid-cols-[1fr_1fr]">
      <section className="space-y-4">
        <div>
          <h1 className="text-2xl font-semibold">Staff accounts</h1>
          <p className="text-sm text-muted-foreground">Add a new doctor or crew member and create their login in one step.</p>
        </div>
        <div className="flex gap-2">
          <Button size="sm" variant={kind === "doctor" ? "default" : "outline"} onClick={() => switchKind("doctor")}>🩺 New doctor</Button>
          <Button size="sm" variant={kind === "crew" ? "default" : "outline"} onClick={() => switchKind("crew")}>🚑 New crew member</Button>
        </div>

        {done && (
          <div className="space-y-1 rounded-lg border border-[var(--success)] bg-[var(--success-bg)] p-3 text-sm">
            <div className="font-semibold">✅ {done.name} added ({label} #{done.id}) · login <b>{done.username}</b></div>
            <div>Next: {done.kind === "doctor"
              ? <>set their weekly working hours in <b>Setup &amp; sync status</b>, so patients can book them.</>
              : <>give them shifts on a car in <b>Setup &amp; sync status</b>.</>}
              {" "}Tell them the temporary password in person.</div>
          </div>
        )}

        <div className="space-y-3 rounded-lg border p-4 text-sm">
          <fieldset disabled={!!pending} className={`grid grid-cols-2 gap-3 ${pending ? "opacity-50" : ""}`}>
            <p className="col-span-2 font-semibold">1. The {label}</p>
            <label className="space-y-1"><span>Full name *</span><input className={input} value={f.full_name} onChange={set("full_name")} /></label>
            <label className="space-y-1"><span>Licence no. {kind === "doctor" && "*"}</span><input className={input} value={f.license_no} onChange={set("license_no")} /></label>
            {kind === "doctor" ? (
              <>
                <label className="space-y-1"><span>Specialty *</span>
                  <select className={input} value={f.specialty_code} onChange={set("specialty_code")}>
                    <option value="">Choose…</option>
                    {specialties.map((s) => <option key={s.specialty_code} value={s.specialty_code}>{s.name}</option>)}
                  </select></label>
                <label className="space-y-1"><span>Area *</span>
                  <select className={input} value={f.area_id} onChange={set("area_id")}>
                    <option value="">Choose…</option>
                    {areas.map((a) => <option key={a.area_id} value={a.area_id}>{a.area_name}</option>)}
                  </select></label>
                <label className="space-y-1"><span>Phone *</span><input className={input} value={f.phone} onChange={set("phone")} /></label>
                <label className="space-y-1"><span>Email *</span><input type="email" className={input} value={f.email} onChange={set("email")} /></label>
                <p className="col-span-2 text-xs text-muted-foreground">Works at {clinic?.name ?? "the hospital"}.</p>
              </>
            ) : (
              <>
                <label className="space-y-1"><span>Role *</span>
                  <select className={input} value={f.role} onChange={set("role")}>
                    <option value="">Choose…</option>
                    {ROLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select></label>
                <label className="space-y-1"><span>Phone *</span><input className={input} value={f.phone} onChange={set("phone")} /></label>
              </>
            )}
          </fieldset>

          <div className="grid grid-cols-2 gap-3 border-t pt-3">
            <p className="col-span-2 font-semibold">2. Their login</p>
            {pending && <p className="col-span-2 rounded-md bg-[var(--warning-bg)] p-2 text-xs">{pending.name} is saved ({label} #{pending.id}). Only the login is missing: change the username or password and press <b>Create login</b>.</p>}
            <label className="space-y-1"><span>Username *</span>
              <input className={`${input} ${usernameTaken ? "border-[var(--danger)]" : ""}`} value={f.username} onChange={set("username")} autoComplete="off" />
              {usernameTaken && <span className="text-xs text-[var(--danger)]">Already taken.</span>}</label>
            <label className="space-y-1"><span>Temporary password *</span>
              <input type="password" className={input} value={f.password} onChange={set("password")} autoComplete="new-password" /></label>
            <p className="col-span-2 text-xs text-muted-foreground">At least 8 characters. Tell it to the person directly, never by chat or email.</p>
          </div>

          {missing.length > 0 && <p className="text-xs text-muted-foreground">Still needed: {missing.join(", ")}.</p>}
          <Button disabled={busy || missing.length > 0} onClick={save}>{busy ? "Saving…" : pending ? "Create login" : `Add ${label} and create login`}</Button>
        </div>
      </section>

      <section className="space-y-2 text-sm">
        <h2 className="pt-1 font-semibold">{kind === "doctor" ? "🩺 Doctors" : "🚑 Crew"} ({rows.length})</h2>
        <div className="max-h-[600px] overflow-auto rounded-lg border">
          <table className="w-full">
            <thead className="sticky top-0 bg-white text-left text-xs text-muted-foreground"><tr><th className="px-3 py-2">#</th><th>Name</th><th>{kind === "doctor" ? "Specialty" : "Role"}</th><th>Login</th></tr></thead>
            <tbody>
              {[...rows].sort((a, b) => b.id - a.id).map((r) => (
                <tr key={r.id} className={`border-t ${done?.kind === kind && done.id === r.id ? "bg-[var(--success-bg)]" : ""}`}>
                  <td className="px-3 py-1.5 text-muted-foreground">{r.id}</td>
                  <td className="font-medium">{r.name}</td>
                  <td>{r.detail}</td>
                  <td>{r.login ?? <span className="text-muted-foreground">none</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-muted-foreground">Newest first. Patients are added in Register patient.</p>
      </section>
    </div>
  );
}
