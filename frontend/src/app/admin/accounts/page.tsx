"use client";
// Admin: create login accounts for doctors, crew and patients (SY-002). The person must exist first
// (doctors and crew in Setup, patients in Register patient); the account links a username to them.
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import type { CrewMemberRead, DoctorRead, PatientRead, Role, UserRead } from "@/lib/types";

const input = "w-full rounded-md border px-2 py-1.5 text-sm";
type Kind = "doctor" | "crew" | "patient";
const KINDS: { value: Kind; label: string; where: string }[] = [
  { value: "doctor", label: "🩺 Doctor", where: "Add new doctors in Setup & sync status first." },
  { value: "crew", label: "🚑 Crew", where: "Add new crew members in Setup & sync status first." },
  { value: "patient", label: "🧑 Patient", where: "Register new patients in Register patient first (it can also create the login there)." },
];

export default function AccountsPage() {
  const [kind, setKind] = useState<Kind>("doctor");
  const [doctors, setDoctors] = useState<DoctorRead[]>([]);
  const [crew, setCrew] = useState<CrewMemberRead[]>([]);
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [users, setUsers] = useState<UserRead[]>([]);
  const [personId, setPersonId] = useState<number | "">("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);

  const loadUsers = useCallback(() => { api.listUsers().then((p) => setUsers(p.items)).catch((e) => toast.error(`Couldn't load accounts: ${(e as Error).message}`)); }, []);
  useEffect(() => {
    api.listDoctors().then((p) => setDoctors(p.items)).catch(() => {});
    api.listCrewMembers().then((p) => setCrew(p.items)).catch(() => {});
    api.listPatients().then((p) => setPatients(p.items)).catch(() => {});
    loadUsers();
  }, [loadUsers]);

  const accountOf = (k: Kind, id: number) => users.find((u) => (k === "doctor" ? u.doctor_id : k === "crew" ? u.crew_member_id : u.patient_id) === id);
  const people: { id: number; name: string }[] =
    kind === "doctor" ? doctors.map((d) => ({ id: d.doctor_id, name: `${d.full_name} · ${d.specialty_code}` }))
      : kind === "crew" ? crew.map((c) => ({ id: c.crew_member_id, name: `${c.full_name} · ${c.role.replaceAll("_", " ")}` }))
        : patients.map((p) => ({ id: p.patient_id, name: `#${p.patient_id} ${p.full_name}` }));
  const withoutAccount = people.filter((p) => !accountOf(kind, p.id));

  const missing = [
    !personId && "the person",
    username.trim().length < 3 && "a username (3+ characters)",
    users.some((u) => u.username === username.trim()) && "a username nobody uses yet",
    password.length < 8 && "a temporary password (8+ characters)",
  ].filter(Boolean) as string[];

  const save = async () => {
    setBusy(true);
    try {
      const u = await api.createUser({
        username: username.trim(), password, role: kind as Role,
        doctor_id: kind === "doctor" ? Number(personId) : null,
        crew_member_id: kind === "crew" ? Number(personId) : null,
        patient_id: kind === "patient" ? Number(personId) : null,
      });
      toast.success(`Account ${u.username} created. Give them the temporary password in person.`);
      setPersonId(""); setUsername(""); setPassword("");
      loadUsers();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };

  const listed = users.filter((u) => u.role === kind);
  return (
    <div className="grid max-w-5xl grid-cols-1 gap-6 lg:grid-cols-[1fr_1fr]">
      <section className="space-y-4">
        <div>
          <h1 className="text-2xl font-semibold">Accounts</h1>
          <p className="text-sm text-muted-foreground">Create a login for a doctor, crew member or patient.</p>
        </div>
        <div className="flex gap-2">
          {KINDS.map((k) => (
            <Button key={k.value} size="sm" variant={kind === k.value ? "default" : "outline"} onClick={() => { setKind(k.value); setPersonId(""); }}>{k.label}</Button>
          ))}
        </div>
        <div className="space-y-3 rounded-lg border p-4 text-sm">
          <label className="block space-y-1"><span className="font-medium">Person *</span>
            <select className={input} value={personId} onChange={(e) => setPersonId(e.target.value ? Number(e.target.value) : "")}>
              <option value="">Choose… ({withoutAccount.length} without a login)</option>
              {withoutAccount.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            <span className="text-xs text-muted-foreground">{KINDS.find((k) => k.value === kind)!.where}</span>
          </label>
          <label className="block space-y-1"><span className="font-medium">Username *</span>
            <input className={input} value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" />
          </label>
          <label className="block space-y-1"><span className="font-medium">Temporary password *</span>
            <input type="password" className={input} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" />
            <span className="text-xs text-muted-foreground">At least 8 characters. Tell it to the person directly, never by chat or email.</span>
          </label>
          {missing.length > 0 && <p className="text-xs text-muted-foreground">Still needed: {missing.join(", ")}.</p>}
          <Button disabled={busy || missing.length > 0} onClick={save}>{busy ? "Creating…" : "Create account"}</Button>
        </div>
      </section>

      <section className="space-y-2 text-sm">
        <h2 className="pt-1 font-semibold">{KINDS.find((k) => k.value === kind)!.label} accounts ({listed.length})</h2>
        <div className="max-h-[560px] overflow-auto rounded-lg border">
          <table className="w-full">
            <thead className="sticky top-0 bg-white text-left text-xs text-muted-foreground"><tr><th className="px-3 py-2">Username</th><th>Person</th><th>Active</th></tr></thead>
            <tbody>
              {listed.map((u) => {
                const id = kind === "doctor" ? u.doctor_id : kind === "crew" ? u.crew_member_id : u.patient_id;
                return (
                  <tr key={u.user_id} className="border-t">
                    <td className="px-3 py-1.5 font-medium">{u.username}</td>
                    <td>{people.find((p) => p.id === id)?.name ?? (id ? `#${id}` : "–")}</td>
                    <td>{u.is_active ? "✓" : "–"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
