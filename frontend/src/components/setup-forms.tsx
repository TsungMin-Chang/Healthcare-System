"use client";
// Admin setup forms (ADM-002, SD-001) and the unsigned-records list (DM-005).
// Doctors: weekly hours with a setting (hospital / home visit) and, for home visits, the car they ride in (v4).
// Patrol cars: add a car, its weekly area schedule, its equipment. Crew: shifts on a car.
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import { HALF_DAYS, fmtDateTime, fmtTime, tpeIso } from "@/lib/time";
import type {
  AreaRead, CarEquipmentRead, CrewAssignmentRead, CrewMemberRead, DoctorAvailabilityRead, DoctorRead, EquipmentRead,
  PatientRead, PatrolCarRead, PatrolScheduleRead, UnsignedDiagnosis,
} from "@/lib/types";
import { BOOKING_HORIZON_END, DEMO_DATE, TODAY } from "@/mocks/data";

const input = "rounded-md border px-2 py-1.5 text-sm";
const th = "border-b text-left text-muted-foreground";
const err = (e: unknown) => toast.error((e as Error).message);
export const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]; // day_of_week 0-6, as in PostgreSQL
const hm = (t: string) => t.slice(0, 5); // "09:00:00" -> "09:00" (a weekly time, no date)

// =====================================================================================
// Doctors and their weekly hours
// =====================================================================================
export function DoctorsSetup() {
  const [doctors, setDoctors] = useState<DoctorRead[]>([]);
  const [cars, setCars] = useState<PatrolCarRead[]>([]);
  const [sel, setSel] = useState<number | null>(null);
  const [hours, setHours] = useState<DoctorAvailabilityRead[]>([]);
  // Normal hours are whole booking windows (team update 20 Dec); free times only for on-call hours.
  const [f, setF] = useState({ day: 1, kind: "morning" as "morning" | "afternoon" | "oncall", start: "17:00", end: "23:59", setting: "hospital" as "hospital" | "home_visit", car: "" as number | "" });
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.listDoctors().then((p) => { setDoctors(p.items); setSel((s) => s ?? p.items[0]?.doctor_id ?? null); }).catch(err);
    api.listPatrolCars().then((p) => setCars(p.items)).catch(() => {});
  }, []);
  const load = useCallback(async () => { if (sel) setHours(await api.listAvailabilities(sel).catch((e) => { err(e); return []; })); }, [sel]);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- reload when the doctor changes
  useEffect(() => { load(); }, [load]);
  const plate = (id?: number | null) => cars.find((c) => c.patrol_car_id === id)?.plate_number ?? `car #${id}`;

  const onCall = f.kind === "oncall";
  const win = onCall ? null : HALF_DAYS[f.kind === "morning" ? "Morning" : "Afternoon"];
  const setting = onCall ? "hospital" : f.setting; // on-call doctors are at the hospital
  const missing = onCall && f.end <= f.start ? "The end must be after the start." : setting === "home_visit" && !f.car ? "Home-visit hours need the car the doctor rides in." : null;
  async function add() {
    setBusy(true);
    try {
      await api.addAvailability(sel!, {
        day_of_week: f.day,
        start_time: `${win ? win.from : f.start}:00`, end_time: `${win ? win.to : f.end}:00`,
        slot_type: onCall ? "emergency" : "regular", setting, patrol_car_id: setting === "home_visit" ? Number(f.car) : null,
      });
      toast.success("Hours added. Slots for the next 14 days follow from them.");
      await load();
    } catch (e) {
      const code = e instanceof ApiError ? e.code : undefined;
      toast.error(
        code === "invalid_value" ? "Normal hours must be a whole window: morning 08:30–12:00 or afternoon 13:30–17:00."
        : code === "availability_overlap" ? "These hours overlap this doctor's other hours on that day."
        : (e as Error).message,
      );
    } finally { setBusy(false); }
  }
  /** "Morning", "Afternoon" or "On call 17:00–23:59" for a weekly-hours row. */
  const hoursLabel = (h: DoctorAvailabilityRead) => {
    const a = hm(h.start_time), b = hm(h.end_time);
    if (h.slot_type === "emergency") return `On call ${a}–${b}`;
    if (a === HALF_DAYS.Morning.from && b === HALF_DAYS.Morning.to) return `Morning (${a}–${b})`;
    if (a === HALF_DAYS.Afternoon.from && b === HALF_DAYS.Afternoon.to) return `Afternoon (${a}–${b})`;
    return `${a}–${b}`;
  };
  async function remove(h: DoctorAvailabilityRead) {
    if (!window.confirm(`Remove ${DAYS[h.day_of_week]} ${hm(h.start_time)}–${hm(h.end_time)}? Future free slots are regenerated; booked visits stay.`)) return;
    try { await api.deleteAvailability(h.doctor_id, h.availability_id); toast.success("Removed"); await load(); } catch (e) { err(e); }
  }

  return (
    <div className="grid grid-cols-[1fr_1.3fr] gap-6">
      <table className="w-full self-start text-sm">
        <thead className={th}><tr><th className="py-2">#</th><th>Name</th><th>Dept.</th><th>License</th></tr></thead>
        <tbody>{doctors.map((d) => (
          <tr key={d.doctor_id} onClick={() => setSel(d.doctor_id)} className={`cursor-pointer border-b ${sel === d.doctor_id ? "bg-[var(--brand-primary-soft)]" : "hover:bg-neutral-50"}`}>
            <td className="py-2">{d.doctor_id}</td><td>{d.full_name}</td><td>{d.specialty_code}</td><td className="font-mono text-xs">{d.license_no}</td>
          </tr>
        ))}</tbody>
      </table>

      {sel && (
        <section className="space-y-3 text-sm">
          <h3 className="font-semibold">Weekly hours · {doctors.find((d) => d.doctor_id === sel)?.full_name}</h3>
          {hours.length === 0 && <p className="text-muted-foreground">No weekly hours yet.</p>}
          {hours.map((h) => (
            <div key={h.availability_id} className="flex items-center justify-between border-b py-1">
              <span><b className="inline-block w-10">{DAYS[h.day_of_week]}</b> {hoursLabel(h)} · {h.slot_type === "emergency" ? "🚨 emergencies only (not bookable)" : h.setting === "home_visit" ? `🚑 home visits in ${plate(h.patrol_car_id)}` : "🏥 hospital / video"}</span>
              <Button size="sm" variant="ghost" onClick={() => remove(h)}>Remove</Button>
            </div>
          ))}
          <div className="space-y-2 rounded-lg border p-3">
            <div className="font-medium">Add hours</div>
            <div className="flex flex-wrap items-end gap-2">
              <select className={input} value={f.day} onChange={(e) => setF({ ...f, day: Number(e.target.value) })}>{DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select>
              <select className={input} value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as typeof f.kind, car: "" })}>
                <option value="morning">☀️ Morning {HALF_DAYS.Morning.from}–{HALF_DAYS.Morning.to}</option>
                <option value="afternoon">🌇 Afternoon {HALF_DAYS.Afternoon.from}–{HALF_DAYS.Afternoon.to}</option>
                <option value="oncall">🚨 On call (emergencies)</option>
              </select>
              {onCall && (
                <>
                  <input type="time" className={input} value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} />
                  <span className="pb-2">–</span>
                  <input type="time" className={input} value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} />
                </>
              )}
              {!onCall && (
                <select className={input} value={f.setting} onChange={(e) => setF({ ...f, setting: e.target.value as typeof f.setting, car: "" })}>
                  <option value="hospital">🏥 Hospital / video</option><option value="home_visit">🚑 Home visits</option>
                </select>
              )}
              {setting === "home_visit" && (
                <select className={input} value={f.car} onChange={(e) => setF({ ...f, car: e.target.value ? Number(e.target.value) : "" })}>
                  <option value="">Rides in car…</option>
                  {cars.map((c) => <option key={c.patrol_car_id} value={c.patrol_car_id}>{c.plate_number}</option>)}
                </select>
              )}
            </div>
            {missing && <p className="text-xs text-[var(--warning)]">{missing}</p>}
            <Button size="sm" disabled={busy || !!missing} onClick={add}>Add hours</Button>
            <p className="text-xs text-muted-foreground">Normal hours are a whole window. On-call hours are for emergencies only (patients can&apos;t book them) and are at the hospital. A car carries one doctor at a time; a clash is refused.</p>
          </div>
        </section>
      )}
    </div>
  );
}

// =====================================================================================
// Patrol cars: add, weekly area schedule (SD-001), equipment (ADM-002)
// =====================================================================================
export function CarsSetup() {
  const [cars, setCars] = useState<PatrolCarRead[]>([]);
  const [areas, setAreas] = useState<AreaRead[]>([]);
  const [catalogue, setCatalogue] = useState<EquipmentRead[]>([]);
  const [sel, setSel] = useState<number | null>(null);
  const [sched, setSched] = useState<PatrolScheduleRead[]>([]);
  const [equip, setEquip] = useState<CarEquipmentRead[]>([]);
  const [plate, setPlate] = useState("");
  const [model, setModel] = useState("");
  const [s, setS] = useState({ area: "" as number | "", day: 1, start: "08:00", end: "18:00", coverage: "routine" as "routine" | "emergency" });
  const [e, setE] = useState({ item: "" as number | "", qty: 1, expiry: "" });
  const [busy, setBusy] = useState(false);

  const loadCars = useCallback(async () => {
    try { const p = await api.listPatrolCars(); setCars(p.items); setSel((x) => x ?? p.items[0]?.patrol_car_id ?? null); } catch (x) { err(x); }
  }, []);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- load on open
  useEffect(() => { loadCars(); api.listAreas().then((p) => setAreas(p.items)).catch(() => {}); api.listEquipment().then((p) => setCatalogue(p.items)).catch(() => {}); }, [loadCars]);
  const loadCar = useCallback(async () => {
    if (!sel) return;
    try { setSched((await api.listPatrolSchedules({ patrol_car_id: sel })).items); setEquip(await api.listCarEquipment(sel)); } catch (x) { err(x); }
  }, [sel]);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- reload when the car changes
  useEffect(() => { loadCar(); }, [loadCar]);
  const areaName = (id: number) => areas.find((a) => a.area_id === id)?.area_name ?? `area #${id}`;

  async function run(f: () => Promise<unknown>, ok: string, after: () => Promise<void>) {
    setBusy(true);
    try { await f(); toast.success(ok); await after(); } catch (x) { err(x); } finally { setBusy(false); }
  }

  return (
    <div className="grid grid-cols-[1fr_1.3fr] gap-6">
      <div className="space-y-3">
        <table className="w-full text-sm">
          <thead className={th}><tr><th className="py-2">#</th><th>Plate</th><th>Model</th><th>Status</th><th>Last seen</th></tr></thead>
          <tbody>{cars.map((c) => (
            <tr key={c.patrol_car_id} onClick={() => setSel(c.patrol_car_id)} className={`cursor-pointer border-b ${sel === c.patrol_car_id ? "bg-[var(--brand-primary-soft)]" : "hover:bg-neutral-50"}`}>
              <td className="py-2">{c.patrol_car_id}</td><td className="font-medium">{c.plate_number}</td><td>{c.vehicle_model ?? "–"}</td><td><StatusBadge value={c.status} /></td><td>{fmtDateTime(c.last_seen_at)}</td>
            </tr>
          ))}</tbody>
        </table>
        <div className="flex flex-wrap items-end gap-2 rounded-lg border p-3 text-sm">
          <div className="w-full font-medium">Register a patrol car</div>
          <input className={input} value={plate} onChange={(x) => setPlate(x.target.value)} placeholder="Plate *, e.g. HC-1205" />
          <input className={input} value={model} onChange={(x) => setModel(x.target.value)} placeholder="Model (optional)" />
          <Button size="sm" disabled={busy || !plate.trim()} onClick={() => run(() => api.createPatrolCar({ plate_number: plate.trim(), vehicle_model: model.trim() || null }), `${plate.trim()} registered`, async () => { setPlate(""); setModel(""); await loadCars(); })}>Add car</Button>
        </div>
      </div>

      {sel && (
        <div className="space-y-4 text-sm">
          <section className="space-y-2">
            <h3 className="font-semibold">Weekly area schedule · {cars.find((c) => c.patrol_car_id === sel)?.plate_number}</h3>
            {sched.length === 0 && <p className="text-muted-foreground">Not assigned to any area yet.</p>}
            {sched.map((x) => (
              <div key={x.patrol_schedule_id} className="flex items-center justify-between border-b py-1">
                <span><b className="inline-block w-10">{DAYS[x.day_of_week]}</b> {hm(x.start_time)}–{hm(x.end_time)} · {areaName(x.area_id)} {x.coverage_type === "emergency" && <StatusBadge value="urgency-2" label="emergency cover" />}</span>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => window.confirm("Remove this schedule entry?") && run(() => api.deletePatrolSchedule(x.patrol_schedule_id), "Removed", loadCar)}>Remove</Button>
              </div>
            ))}
            <div className="flex flex-wrap items-end gap-2 rounded-lg border p-3">
              <select className={input} value={s.area} onChange={(x) => setS({ ...s, area: x.target.value ? Number(x.target.value) : "" })}>
                <option value="">Area…</option>{areas.map((a) => <option key={a.area_id} value={a.area_id}>{a.area_name}</option>)}
              </select>
              <select className={input} value={s.day} onChange={(x) => setS({ ...s, day: Number(x.target.value) })}>{DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select>
              <input type="time" className={input} value={s.start} onChange={(x) => setS({ ...s, start: x.target.value })} />
              <input type="time" className={input} value={s.end} onChange={(x) => setS({ ...s, end: x.target.value })} />
              <select className={input} value={s.coverage} onChange={(x) => setS({ ...s, coverage: x.target.value as typeof s.coverage })}>
                <option value="routine">Routine</option><option value="emergency">Emergency cover</option>
              </select>
              <Button size="sm" disabled={busy || !s.area || s.end <= s.start}
                onClick={() => run(() => api.createPatrolSchedule({ patrol_car_id: sel, area_id: Number(s.area), day_of_week: s.day, start_time: `${s.start}:00`, end_time: `${s.end}:00`, coverage_type: s.coverage }), "Schedule added", loadCar)}>Assign</Button>
            </div>
          </section>

          <section className="space-y-2">
            <h3 className="font-semibold">Equipment on board</h3>
            {equip.length === 0 && <p className="text-muted-foreground">No equipment.</p>}
            {equip.map((x) => (
              <div key={x.car_equipment_id} className="flex items-center justify-between border-b py-1">
                <span>{x.equipment.name} × {x.quantity}{x.expiration_date && <span className="text-muted-foreground"> · expires {x.expiration_date}</span>} <StatusBadge value={x.status === "ok" ? "ok" : "mismatch"} label={x.status} /></span>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => window.confirm(`Remove ${x.equipment.name} from this car?`) && run(() => api.removeCarEquipment(sel, x.car_equipment_id), "Removed", loadCar)}>Remove</Button>
              </div>
            ))}
            <div className="flex flex-wrap items-end gap-2 rounded-lg border p-3">
              <select className={input} value={e.item} onChange={(x) => setE({ ...e, item: x.target.value ? Number(x.target.value) : "" })}>
                <option value="">Equipment…</option>{catalogue.map((c) => <option key={c.equipment_id} value={c.equipment_id}>{c.name}</option>)}
              </select>
              <input type="number" min={1} className={`${input} w-20`} value={e.qty} onChange={(x) => setE({ ...e, qty: Number(x.target.value) })} />
              <label className="space-y-1"><span className="text-xs">Expires (optional)</span><input type="date" className={input} value={e.expiry} onChange={(x) => setE({ ...e, expiry: x.target.value })} /></label>
              <Button size="sm" disabled={busy || !e.item || e.qty < 1}
                onClick={() => run(() => api.addCarEquipment(sel, { equipment_id: Number(e.item), quantity: e.qty, expiration_date: e.expiry || null, status: "ok" }), "Equipment added", async () => { setE({ item: "", qty: 1, expiry: "" }); await loadCar(); })}>Add</Button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

// =====================================================================================
// Crew & shifts (ADM-002)
// =====================================================================================
export function CrewSetup() {
  const [date, setDate] = useState(DEMO_DATE);
  const [members, setMembers] = useState<CrewMemberRead[]>([]);
  const [shifts, setShifts] = useState<CrewAssignmentRead[]>([]);
  const [cars, setCars] = useState<PatrolCarRead[]>([]);
  const [f, setF] = useState({ crew: "" as number | "", car: "" as number | "", start: "08:00", end: "17:00" });
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api.listCrewMembers().then((p) => setMembers(p.items)).catch(err);
    api.listPatrolCars().then((p) => setCars(p.items)).catch(() => {});
  }, []);
  const load = useCallback(async () => { setShifts((await api.listCrewAssignments(date).catch(() => ({ items: [] as CrewAssignmentRead[] }))).items); }, [date]);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- reload when the date changes
  useEffect(() => { load(); }, [load]);
  const plate = (id: number) => cars.find((c) => c.patrol_car_id === id)?.plate_number ?? `#${id}`;

  async function add() {
    setBusy(true);
    try {
      await api.createShift({ crew_member_id: Number(f.crew), patrol_car_id: Number(f.car), starts_at: tpeIso(date, f.start), ends_at: tpeIso(date, f.end) });
      toast.success("Shift added"); await load();
    } catch (e) { err(e); } finally { setBusy(false); }
  }
  async function remove(x: CrewAssignmentRead) {
    if (!window.confirm("Remove this shift?")) return;
    try { await api.deleteShift(x.assignment_id); toast.success("Removed"); await load(); } catch (e) { err(e); }
  }

  return (
    <div className="space-y-4 text-sm">
      <label className="flex items-center gap-2">Day <input type="date" min={TODAY} max={BOOKING_HORIZON_END} className={input} value={date} onChange={(e) => e.target.value && setDate(e.target.value)} /></label>
      <table className="w-full">
        <thead className={th}><tr><th className="py-2">#</th><th>Name</th><th>Role</th><th>Status</th><th>Shift on {date}</th></tr></thead>
        <tbody>{members.map((m) => {
          const s = shifts.filter((x) => x.crew_member_id === m.crew_member_id);
          return (
            <tr key={m.crew_member_id} className="border-b align-top">
              <td className="py-2">{m.crew_member_id}</td><td>{m.full_name}</td><td>{m.role}</td>
              <td><StatusBadge value={m.status === "active" ? "ok" : "past"} label={m.status} /></td>
              <td>{s.length ? s.map((x) => (
                <div key={x.assignment_id} className="flex items-center gap-2">🚑 {plate(x.patrol_car_id)} · {fmtTime(x.shift_start)}–{fmtTime(x.shift_end)}
                  <Button size="sm" variant="ghost" onClick={() => remove(x)}>Remove</Button></div>
              )) : <span className="text-muted-foreground">off</span>}</td>
            </tr>
          );
        })}</tbody>
      </table>
      <div className="flex flex-wrap items-end gap-2 rounded-lg border p-3">
        <div className="w-full font-medium">Add a shift on {date}</div>
        <select className={input} value={f.crew} onChange={(e) => setF({ ...f, crew: e.target.value ? Number(e.target.value) : "" })}>
          <option value="">Crew member…</option>
          {members.filter((m) => m.status === "active").map((m) => <option key={m.crew_member_id} value={m.crew_member_id}>{m.full_name} ({m.role})</option>)}
        </select>
        <select className={input} value={f.car} onChange={(e) => setF({ ...f, car: e.target.value ? Number(e.target.value) : "" })}>
          <option value="">Car…</option>{cars.map((c) => <option key={c.patrol_car_id} value={c.patrol_car_id}>{c.plate_number}</option>)}
        </select>
        <input type="time" className={input} value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} />
        <input type="time" className={input} value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} />
        <Button size="sm" disabled={busy || !f.crew || !f.car || f.end <= f.start} onClick={add}>Add shift</Button>
        <span className="text-xs text-muted-foreground">Overlapping shifts for one person are refused.</span>
      </div>
    </div>
  );
}

// =====================================================================================
// DM-005: records not signed yet (doctor: their own; admin: everyone's)
// =====================================================================================
export function UnsignedList({ doctorId, compact = false, reloadKey = 0, onOpen }: {
  doctorId?: number; compact?: boolean; reloadKey?: number;
  onOpen?: (patient_id: number, diagnosis_id: number) => void; // doctor: open the record to sign it
}) {
  const [rows, setRows] = useState<UnsignedDiagnosis[]>([]);
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [doctors, setDoctors] = useState<DoctorRead[]>([]);
  // reloadKey changes when a record on the page is signed or changed, so the list refreshes.
  useEffect(() => { api.listUnsigned({ doctor_id: doctorId, overdue_only: overdueOnly }).then(setRows).catch(err); }, [doctorId, overdueOnly, reloadKey]);
  useEffect(() => {
    api.listPatients().then((p) => setPatients(p.items)).catch(() => {});
    if (!doctorId) api.listDoctors().then((p) => setDoctors(p.items)).catch(() => {});
  }, [doctorId]);
  const name = (id: number) => patients.find((p) => p.patient_id === id)?.full_name ?? `Patient #${id}`;
  const doctor = (id: number) => doctors.find((d) => d.doctor_id === id)?.full_name ?? `Doctor #${id}`;
  const overdue = rows.filter((r) => r.overdue).length;
  // Always shown (also when empty), so the doctor sees there is nothing to sign and can use "overdue only".
  return (
    <section className={`space-y-2 rounded-lg border text-sm ${compact ? "p-2" : "p-3"} ${overdue ? "border-[var(--danger)]" : ""}`}>
      <div className="flex flex-wrap items-center gap-2">
        <b>✍️ Not signed yet: {rows.length}</b>
        {overdue > 0 && <StatusBadge value="mismatch" label={`${overdue} over 24 h`} />}
        <label className="ml-auto flex items-center gap-1 text-xs"><input type="checkbox" checked={overdueOnly} onChange={(e) => setOverdueOnly(e.target.checked)} /> overdue only</label>
      </div>
      {rows.length === 0 ? <p className="text-muted-foreground">{overdueOnly ? "No overdue records. ✅" : "Nothing to sign. ✅"}</p> : (
      <table className="w-full">
        <thead className="border-b text-left text-xs text-muted-foreground">
          <tr><th className="py-1">Medical record</th><th>Patient</th>{!doctorId && <th>Doctor</th>}<th>Created</th><th>Status</th>{onOpen && <th />}</tr>
        </thead>
        <tbody>{rows.map((r) => (
          <tr key={r.diagnosis_id} className="border-b">
            <td className="py-1">Medical record #{r.diagnosis_id}</td><td>{name(r.patient_id)} <span className="text-xs text-muted-foreground">#{r.patient_id}</span></td>
            {!doctorId && <td>{doctor(r.doctor_id)}</td>}
            <td>{Math.round(r.hours_unsigned)} h ago</td>
            <td>{r.overdue ? <StatusBadge value="mismatch" label="overdue" /> : <StatusBadge value="unsigned" />}{r.signature_type === "institutional" && <span className="ml-1 text-xs text-muted-foreground">(temporary institutional signature)</span>}</td>
            {onOpen && <td className="text-right"><Button size="xs" onClick={() => onOpen(r.patient_id, r.diagnosis_id)}>✍️ Sign / Open</Button></td>}
          </tr>
        ))}</tbody>
      </table>
      )}
      {doctorId && onOpen && rows.length > 0 && <p className="text-xs text-muted-foreground">✍️ Sign / Open shows that record below; sign it there.</p>}
    </section>
  );
}
