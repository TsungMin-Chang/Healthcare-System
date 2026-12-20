"use client";
// Doctor: My schedule. RT-008 (mark myself unavailable per slot or for a period; patients get alternatives)
// and RT-005 (a doctor raises an emergency alert for a patient).
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { useAuth } from "@/components/layout/role-provider";
import { URGENCY, UrgencyBadge } from "@/components/realtime-bits";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { careLabel } from "@/lib/modality";
import { fmtDateTime, fmtTime, halfDayOf, tpeDate, tpeIso } from "@/lib/time";
import type { AppointmentBrief, AppointmentRead, EmergencyAlertRead, PatientRead, ResourceUnavailabilityRead, SlotRead, UrgencyLevel } from "@/lib/types";
import { BOOKING_HORIZON_END, DEMO_DATE, addDays, ymd } from "@/mocks/data";

const input = "w-full rounded-md border px-2 py-1.5 text-sm";
const err = (e: unknown) => toast.error((e as Error).message);
const nextDay = (d: string) => ymd(addDays(new Date(`${d}T12:00:00`), 1));
const ms = (iso: string) => new Date(iso).getTime();

export default function SchedulePage() {
  const { user } = useAuth();
  const doctorId = user?.doctor_id ?? 1;
  const [date, setDate] = useState(DEMO_DATE);
  const [slots, setSlots] = useState<SlotRead[]>([]);
  const [windows, setWindows] = useState<ResourceUnavailabilityRead[]>([]);
  const [reason, setReason] = useState("");
  const [needReason, setNeedReason] = useState(false);
  const [from, setFrom] = useState("10:00");
  const [to, setTo] = useState("11:00");
  const [affected, setAffected] = useState<AppointmentBrief[] | null>(null);
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [busy, setBusy] = useState(false);
  const [openedAt] = useState(() => Date.now()); // "now" for hiding past unavailable times
  // Booked slots: which visit and patient they hold.
  const [visits, setVisits] = useState<AppointmentRead[]>([]);
  const [names, setNames] = useState<Record<number, string>>({});

  const load = useCallback(async () => {
    try {
      setSlots(await api.listDoctorSlots(doctorId, tpeIso(date, "00:00"), tpeIso(nextDay(date), "00:00")));
      setWindows((await api.listUnavailabilities({ resource_type: "doctor", resource_id: doctorId })).items);
      const v = (await api.listAppointments({ date, doctor_id: doctorId, limit: 200 })).items.filter((a) => a.status === "requested" || a.status === "confirmed");
      setVisits(v);
      const ids = [...new Set(v.map((a) => a.patient_id))];
      const got = await Promise.all(ids.map((id) => api.getPatient(id).then((p) => [id, p.full_name] as const).catch(() => [id, ""] as const)));
      setNames(Object.fromEntries(got));
    } catch (e) { err(e); }
  }, [doctorId, date]);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- reload when the date changes
  useEffect(() => { load(); }, [load]);
  useEffect(() => { api.listPatients().then((p) => setPatients(p.items)).catch(() => {}); }, []);
  const name = (id: number) => patients.find((p) => p.patient_id === id)?.full_name ?? `Patient #${id}`;

  // A window slot holds several patients (time windows); an old 30-minute slot holds one.
  const visitsIn = (s: SlotRead) => {
    const bySlot = visits.filter((a) => a.slot_id === s.slot_id);
    const list = bySlot.length ? bySlot : visits.filter((a) => ms(a.scheduled_start) < ms(s.ends_at) && ms(s.starts_at) < ms(a.scheduled_end));
    return [...list].sort((x, y) => (x.queue_number ?? 99) - (y.queue_number ?? 99));
  };
  const who = (a: AppointmentRead) => names[a.patient_id] || patients.find((p) => p.patient_id === a.patient_id)?.full_name;
  const windowOf = (s: SlotRead) => windows.find((w) => ms(w.starts_at) < ms(s.ends_at) && ms(s.starts_at) < ms(w.ends_at));

  async function markOff(starts_at: string, ends_at: string) {
    if (!reason.trim()) { setNeedReason(true); return toast.error("Type a reason first (top of the page)."); }
    setBusy(true);
    try {
      const r = await api.markUnavailable({ resource_type: "doctor", resource_id: doctorId, starts_at, ends_at, reason: reason.trim() });
      setAffected(r.affected_appointments);
      toast.success(r.affected_appointments.length ? `Saved · ${r.affected_appointments.length} patient(s) asked to pick a new time` : "Saved · no patients affected");
      await load();
    } catch (e) { err(e); } finally { setBusy(false); }
  }
  async function markOn(w: ResourceUnavailabilityRead, slot?: SlotRead) {
    const whole = slot && !(ms(w.starts_at) === ms(slot.starts_at) && ms(w.ends_at) === ms(slot.ends_at));
    if (whole && !window.confirm(`This time is part of a longer unavailable period (${fmtTime(w.starts_at)}–${fmtTime(w.ends_at)}). Make that whole period available again?`)) return;
    setBusy(true);
    try { await api.cancelUnavailability(w.unavailability_id); toast.success("Available again"); await load(); } catch (e) { err(e); } finally { setBusy(false); }
  }

  const blocks = [
    { title: "☀️ Morning", rows: slots.filter((s) => halfDayOf(s.starts_at) === "Morning") },
    { title: "🌇 Afternoon", rows: slots.filter((s) => halfDayOf(s.starts_at) === "Afternoon") },
  ];

  return (
    <div className="grid max-w-6xl grid-cols-[1fr_360px] gap-6">
      <div className="space-y-4">
        <div>
          <h1 className="text-2xl font-semibold">My schedule</h1>
          <p className="text-sm text-muted-foreground">Can&apos;t make a time? Type a reason, then press ⛔ Unavailable. The time turns red and stays here; press ✓ Available to undo. Booked patients are offered another time.</p>
        </div>
        <div className="flex flex-wrap items-end gap-3 text-sm">
          <label className="space-y-1"><div className="font-medium">Day</div>
            <input type="date" min={DEMO_DATE} max={BOOKING_HORIZON_END} className="rounded-md border px-2 py-1.5" value={date} onChange={(e) => e.target.value && setDate(e.target.value)} />
          </label>
          <label className="min-w-64 flex-1 space-y-1"><div className="font-medium">Reason (used for every change below) *</div>
            <input className={`${input} ${needReason && !reason.trim() ? "border-[var(--danger)] ring-1 ring-[var(--danger)]" : ""}`} value={reason} onChange={(e) => { setReason(e.target.value); setNeedReason(false); }} />
            {needReason && !reason.trim() && <span className="text-xs text-[var(--danger)]">Required before marking a time unavailable.</span>}
          </label>
        </div>

        <div className="grid grid-cols-2 gap-4">
          {blocks.map((b) => (
            <section key={b.title} className="space-y-1.5">
              <div className="text-xs font-semibold">{b.title}</div>
              {b.rows.length === 0 && <p className="text-xs text-muted-foreground">No slots.</p>}
              {b.rows.map((s) => {
                const w = windowOf(s);
                return (
                  <div key={s.slot_id} className={`flex items-center justify-between gap-2 rounded-md border-2 px-2 py-1.5 text-sm ${w ? "border-[var(--danger)] bg-[var(--danger-bg)]" : "border-transparent bg-white ring-1 ring-border"}`}>
                    <div>
                      <b>{fmtTime(s.starts_at)}–{fmtTime(s.ends_at)}</b>{" "}
                      <span className="text-xs text-muted-foreground">{s.setting === "home_visit" ? `🚑 home visits${s.patrol_car_id ? ` · car #${s.patrol_car_id}` : ""}` : "🏥 hospital / video"}</span>
                      <div className="text-xs">
                        {w ? <span className="font-medium text-[var(--danger)]">⛔ Unavailable · {w.reason}</span>
                          : s.is_free && visitsIn(s).length === 0 ? <span className="text-[var(--success)]">✓ free</span>
                          : visitsIn(s).length === 0 ? <span className="font-medium">📅 booked</span>
                          : (
                            <ul className="space-y-0.5">
                              {visitsIn(s).map((v) => (
                                <li key={v.appointment_id} className="font-medium">
                                  📅 {v.queue_number ? `#${v.queue_number} · ` : ""}Patient {who(v) ? `${who(v)} · ` : ""}patient #{v.patient_id} · appt #{v.appointment_id}
                                </li>
                              ))}
                              {!s.is_free && <li className="text-muted-foreground">window full</li>}
                            </ul>
                          )}
                      </div>
                    </div>
                    {ms(s.ends_at) <= Date.now() ? (
                      <span className="text-xs text-muted-foreground">past</span>
                    ) : w ? (
                      <Button size="sm" disabled={busy} onClick={() => markOn(w, s)}>✓ Available</Button>
                    ) : (
                      <Button size="sm" variant="outline" className="border-[var(--danger)] text-[var(--danger)] hover:bg-[var(--danger-bg)]" disabled={busy} onClick={() => markOff(s.starts_at, s.ends_at)}>⛔ Unavailable</Button>
                    )}
                  </div>
                );
              })}
            </section>
          ))}
        </div>

        <section className="flex flex-wrap items-end gap-2 rounded-lg border p-3 text-sm">
          <div className="w-full font-semibold">Or a whole period on {date}</div>
          <label className="space-y-1"><span>From</span><input type="time" className={input} value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <label className="space-y-1"><span>To</span><input type="time" className={input} value={to} onChange={(e) => setTo(e.target.value)} /></label>
          <Button disabled={busy || to <= from} onClick={() => markOff(tpeIso(date, from), tpeIso(date, to))}>Mark unavailable</Button>
          {to <= from && <span className="text-xs text-[var(--danger)]">The end must be after the start.</span>}
        </section>

        {affected && (
          <section className="space-y-1 rounded-lg border border-[var(--warning)] bg-[var(--warning-bg)] p-3 text-sm">
            <div className="font-semibold">{affected.length === 0 ? "No booked patients in that time." : `${affected.length} booked patient(s) were notified`}</div>
            {affected.map((a) => (
              <div key={a.appointment_id}>#{a.appointment_id} · {fmtTime(a.scheduled_start)} · {careLabel(a.modality)} · {name(a.patient_id)} <StatusBadge value="pending" label="choosing a new time" /></div>
            ))}
          </section>
        )}

        <section className="space-y-1 text-sm">
          <div className="font-semibold">All my unavailable times (every day)</div>
          {(() => {
            const upcoming = windows.filter((w) => ms(w.ends_at) > openedAt).sort((x, y) => ms(x.starts_at) - ms(y.starts_at));
            if (upcoming.length === 0) return <p className="text-muted-foreground">None coming up.</p>;
            return upcoming.map((w) => (
              // Click a row to open that day above, where ✓ Available undoes it.
              <button key={w.unavailability_id} type="button" onClick={() => { setDate(tpeDate(w.starts_at)); window.scrollTo({ top: 0, behavior: "smooth" }); }}
                className="flex w-full items-center justify-between border-b py-1 text-left hover:bg-[var(--brand-primary-soft)]">
                <span>{fmtDateTime(w.starts_at)}–{fmtTime(w.ends_at)} · <span className="text-muted-foreground">{w.reason}</span></span>
                <span className="text-xs text-muted-foreground">open day ›</span>
              </button>
            ));
          })()}
        </section>
      </div>

      <DoctorAlert patients={patients} name={name} />
    </div>
  );
}

/** RT-005: a doctor raises an emergency for one of their patients (e.g. during a video call). */
function DoctorAlert({ patients, name }: { patients: PatientRead[]; name: (id: number) => string }) {
  const [mine, setMine] = useState<EmergencyAlertRead[]>([]);
  const [patientId, setPatientId] = useState<number | "">("");
  const [urgency, setUrgency] = useState<UrgencyLevel>(2);
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => api.listAlerts().then((p) => setMine(p.items)).catch(err);
  useEffect(() => { load(); }, []);

  async function send() {
    if (!window.confirm(`Raise a ${URGENCY[urgency]} emergency for ${name(Number(patientId))}? The dispatcher sends a patrol car to the patient's home.`)) return;
    setBusy(true);
    try {
      const a = await api.createAlert({ patient_id: Number(patientId), urgency_level: urgency, description: description.trim(), source: "doctor" });
      toast.success(`Alert #${a.alert_id} sent to the dispatcher`);
      setDescription(""); setPatientId("");
      await load();
    } catch (e) { err(e); } finally { setBusy(false); }
  }

  return (
    <aside className="space-y-3">
      <section className="space-y-3 rounded-lg border border-[var(--danger)] p-4 text-sm">
        <h2 className="font-semibold text-[var(--danger)]">🚨 Raise an emergency</h2>
        <p className="text-xs text-muted-foreground">For a patient who needs a doctor at home now. The dispatcher sends the nearest car.</p>
        <select className={input} value={patientId} onChange={(e) => setPatientId(e.target.value ? Number(e.target.value) : "")}>
          <option value="">Patient…</option>
          {patients.map((p) => <option key={p.patient_id} value={p.patient_id}>#{p.patient_id} {p.full_name}</option>)}
        </select>
        <div className="flex gap-1">
          {([1, 2, 3] as UrgencyLevel[]).map((u) => <Button key={u} size="sm" variant={urgency === u ? "default" : "outline"} onClick={() => setUrgency(u)}>{URGENCY[u]}</Button>)}
        </div>
        <textarea className={input} rows={2} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="e.g. Oxygen saturation 88% during the video call" />
        <Button className="w-full" variant="destructive" disabled={busy || !patientId || !description.trim()} onClick={send}>Send alert</Button>
      </section>
      <section className="space-y-1 text-sm">
        <div className="font-semibold">Alerts I raised</div>
        {mine.length === 0 && <p className="text-muted-foreground">None.</p>}
        {mine.map((a) => (
          <div key={a.alert_id} className="flex items-center justify-between gap-2 border-b py-1">
            <span>#{a.alert_id} · {name(a.patient_id)} <UrgencyBadge level={a.urgency_level} /></span>
            <StatusBadge value={a.status === "open" ? "pending" : a.status === "dispatched" ? "en_route" : "done"} label={a.status} />
          </div>
        ))}
      </section>
    </aside>
  );
}
