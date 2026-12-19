"use client";
// Admin: Dispatch & reassign.
// Emergencies: RT-005 (phone alert), RT-006 (nearest cars by road), RT-007 (route + delayed visits), GFR-013 (doctor).
// Cars: RT-009 (car unavailable), RT-010 (move its visits). Change log: SY-001 (old plan vs new plan).
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { MapPicker, MapView } from "@/components/map";
import { ReassignmentTable, URGENCY, UrgencyBadge } from "@/components/realtime-bits";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { fmtDateTime, fmtTime, tpeIso } from "@/lib/time";
import type {
  CallerRelationship, DispatchRead, DoctorRead, DispatchUpdateRead, DoctorAssignmentRead, EmergencyAlertRead, PatientRead, PatrolCarPositionCollection,
  PatrolCarRead, PlanChangeRead, PlanTrigger, ReassignmentProposal, ResourceUnavailabilityCreated, ResourceUnavailabilityRead, RouteRead, UrgencyLevel,
  UrgentDoctorCandidateList,
} from "@/lib/types";
import { DEMO_DATE } from "@/mocks/data";

const input = "w-full rounded-md border px-2 py-1.5 text-sm";
const TABS = [
  { id: "alerts", label: "🚨 Emergencies" },
  { id: "cars", label: "🔧 Car unavailable" },
  { id: "log", label: "📜 Change log" },
] as const;
type Tab = (typeof TABS)[number]["id"];
const err = (e: unknown) => toast.error((e as Error).message);
const nextDay = (d: string) => new Date(new Date(`${d}T12:00:00+08:00`).getTime() + 86_400_000).toISOString().slice(0, 10);

export default function DispatchPage() {
  const [tab, setTab] = useState<Tab>("alerts");
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [doctors, setDoctors] = useState<DoctorRead[]>([]);
  useEffect(() => {
    api.listPatients().then((p) => setPatients(p.items)).catch(() => {});
    api.listDoctors().then((p) => setDoctors(p.items)).catch(() => {});
  }, []);
  const name = (id: number) => patients.find((p) => p.patient_id === id)?.full_name ?? `Patient #${id}`;
  const doctor = (id: number) => doctors.find((d) => d.doctor_id === id)?.full_name ?? `Doctor #${id}`;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-semibold">Dispatch & reassign</h1>
        <p className="text-sm text-muted-foreground">Emergencies, cars that break down, and every change to the plan.</p>
      </div>
      <div className="flex gap-1 border-b pb-2">
        {TABS.map((t) => <Button key={t.id} size="sm" variant={tab === t.id ? "default" : "ghost"} onClick={() => setTab(t.id)}>{t.label}</Button>)}
      </div>
      {tab === "alerts" && <Emergencies patients={patients} name={name} doctor={doctor} />}
      {tab === "cars" && <CarsDown name={name} doctor={doctor} />}
      {tab === "log" && <ChangeLog />}
    </div>
  );
}

// =====================================================================================
// Emergencies
// =====================================================================================
function Emergencies({ patients, name, doctor }: { patients: PatientRead[]; name: (id: number) => string; doctor: (id: number) => string }) {
  const [alerts, setAlerts] = useState<EmergencyAlertRead[]>([]);
  const [sel, setSel] = useState<number | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [cars, setCars] = useState<PatrolCarPositionCollection>();

  const refresh = useCallback(async (select?: number) => {
    try {
      const list = (await api.listAlerts()).items;
      setAlerts(list);
      setSel((s) => select ?? s ?? list.find((a) => a.status === "open")?.alert_id ?? null);
      setCars(await api.getCarPositions());
    } catch (e) { err(e); }
  }, []);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- load once on open
  useEffect(() => { refresh(); }, [refresh]);

  const alert = alerts.find((a) => a.alert_id === sel) ?? null;

  return (
    <div className="grid grid-cols-[340px_1fr] gap-6">
      <div className="space-y-3">
        <Button className="w-full" variant={showForm ? "outline" : "default"} onClick={() => setShowForm(!showForm)}>
          {showForm ? "Close the form" : "＋ New alert (phone call)"}
        </Button>
        {showForm && <AlertForm patients={patients} onCreated={(a) => { setShowForm(false); refresh(a.alert_id); }} />}
        <div className="text-xs font-semibold uppercase text-muted-foreground">Alerts · most urgent first</div>
        {alerts.length === 0 && <p className="text-sm text-muted-foreground">No alerts.</p>}
        {alerts.map((a) => (
          <button key={a.alert_id} onClick={() => setSel(a.alert_id)}
            className={`w-full rounded-lg border p-3 text-left text-sm ${a.alert_id === sel ? "border-[var(--brand-primary)] bg-[var(--brand-primary-soft)]" : "hover:bg-neutral-50"} ${a.status === "resolved" || a.status === "cancelled" ? "opacity-60" : ""}`}>
            <div className="flex items-center justify-between gap-2">
              <UrgencyBadge level={a.urgency_level} />
              <StatusBadge value={a.status === "open" ? "pending" : a.status === "dispatched" ? "en_route" : "done"} label={a.status} />
            </div>
            <div className="mt-1 font-medium">#{a.alert_id} · {name(a.patient_id)}</div>
            <div className="line-clamp-1 text-xs text-muted-foreground">{a.description}</div>
            <div className="text-xs text-muted-foreground">{fmtDateTime(a.reported_at)} · {a.source === "phone" ? "📞 phone" : "🩺 doctor"}</div>
          </button>
        ))}
      </div>

      {alert ? <AlertPanel key={alert.alert_id} alert={alert} name={name} doctor={doctor} cars={cars} onChange={() => refresh()} />
        : <p className="text-sm text-muted-foreground">Pick an alert on the left, or enter a new one.</p>}
    </div>
  );
}

/** RT-005: the administrator enters an alert received by phone. */
function AlertForm({ patients, onCreated }: { patients: PatientRead[]; onCreated: (a: EmergencyAlertRead) => void }) {
  const [patientId, setPatientId] = useState<number | "">("");
  const [urgency, setUrgency] = useState<UrgencyLevel>(1);
  const [description, setDescription] = useState("");
  const [caller, setCaller] = useState("");
  const [relationship, setRelationship] = useState<CallerRelationship>("self");
  const [where, setWhere] = useState<"home" | "other">("home");
  const [point, setPoint] = useState<[number, number] | null>(null);
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);
  const patient = patients.find((p) => p.patient_id === patientId);

  const missing = [!patient && "patient", !description.trim() && "what is happening", where === "other" && !point && "the place on the map"].filter(Boolean);

  async function submit() {
    setBusy(true);
    try {
      const a = await api.createAlert({
        patient_id: patient!.patient_id, urgency_level: urgency, description: description.trim(), source: "phone",
        caller_name: caller.trim() || null, caller_relationship: relationship,
        ...(where === "home"
          ? { location_id: patient!.primary_location?.location.location_id ?? null }
          : { location: { location_type: "emergency", address: address.trim() || null, geometry: { type: "Point", coordinates: point! } } }),
      });
      toast.success(`Alert #${a.alert_id} saved`);
      onCreated(a);
    } catch (e) { err(e); } finally { setBusy(false); }
  }

  return (
    <section className="space-y-3 rounded-lg border p-3 text-sm">
      <label className="block space-y-1"><span className="font-medium">Patient *</span>
        <select className={input} value={patientId} onChange={(e) => setPatientId(e.target.value ? Number(e.target.value) : "")}>
          <option value="">Choose…</option>
          {patients.map((p) => <option key={p.patient_id} value={p.patient_id}>#{p.patient_id} {p.full_name}</option>)}
        </select>
      </label>
      <div className="space-y-1">
        <div className="font-medium">Urgency *</div>
        <div className="flex gap-1">
          {([1, 2, 3] as UrgencyLevel[]).map((u) => (
            <Button key={u} size="sm" variant={urgency === u ? "default" : "outline"} onClick={() => setUrgency(u)}>{URGENCY[u]}</Button>
          ))}
        </div>
      </div>
      <label className="block space-y-1"><span className="font-medium">What is happening? *</span>
        <textarea className={input} rows={2} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="e.g. Chest pain for 20 minutes" />
      </label>
      <div className="grid grid-cols-2 gap-2">
        <label className="space-y-1"><span>Caller</span><input className={input} value={caller} onChange={(e) => setCaller(e.target.value)} placeholder="Name" /></label>
        <label className="space-y-1"><span>Relationship</span>
          <select className={input} value={relationship} onChange={(e) => setRelationship(e.target.value as CallerRelationship)}>
            <option value="self">the patient</option><option value="guardian">guardian</option><option value="family">family</option><option value="other">other</option>
          </select>
        </label>
      </div>
      <div className="space-y-1">
        <div className="font-medium">Where is the patient?</div>
        <label className="flex items-center gap-2"><input type="radio" checked={where === "home"} onChange={() => setWhere("home")} /> At home {patient && <span className="text-xs text-muted-foreground">({patient.primary_location?.location.address})</span>}</label>
        <label className="flex items-center gap-2"><input type="radio" checked={where === "other"} onChange={() => setWhere("other")} /> Somewhere else</label>
        {where === "other" && (
          <div className="space-y-1">
            <MapPicker value={point} onPick={(lon, lat) => setPoint([lon, lat])} height={220} />
            <input className={input} value={address} onChange={(e) => setAddress(e.target.value)} placeholder="Address or landmark (optional)" />
          </div>
        )}
      </div>
      {missing.length > 0 && <p className="text-xs text-[var(--warning)]">Still needed: {missing.join(", ")}</p>}
      <Button className="w-full" disabled={busy || missing.length > 0} onClick={submit}>Save alert</Button>
    </section>
  );
}

/** One alert, step by step: nearest cars → confirm → route and delays → doctor → resolve. */
function AlertPanel({ alert, name, doctor, cars, onChange }: { alert: EmergencyAlertRead; name: (id: number) => string; doctor: (id: number) => string; cars?: PatrolCarPositionCollection; onChange: () => void }) {
  const [proposals, setProposals] = useState<DispatchRead[]>([]);
  const [result, setResult] = useState<DispatchUpdateRead | null>(null);
  const [route, setRoute] = useState<RouteRead | null>(null);
  const [moves, setMoves] = useState<ReassignmentProposal[] | null>(null);
  const [doctors, setDoctors] = useState<UrgentDoctorCandidateList | null>(null);
  const [duration, setDuration] = useState(60);
  const [assigned, setAssigned] = useState<DoctorAssignmentRead | null>(null);
  const [busy, setBusy] = useState(false);

  const confirmed = proposals.find((d) => ["confirmed", "acknowledged", "completed"].includes(d.status));
  const open = alert.status === "open" || alert.status === "dispatched";

  const loadDoctors = useCallback(async (carId: number, minutes: number) => {
    try { setDoctors(await api.listUrgentDoctors(alert.alert_id, carId, minutes)); } catch (e) { err(e); }
  }, [alert.alert_id]);

  // Re-opening an alert that already has a car: show the car, its route and (if needed) the doctors.
  useEffect(() => {
    (async () => {
      try {
        const list = await api.listDispatches(alert.alert_id);
        setProposals(list);
        const c = list.find((d) => ["confirmed", "acknowledged", "completed"].includes(d.status));
        if (c) {
          const r = await api.listRoutes({ patrol_car_id: c.patrol_car.patrol_car_id, route_date: DEMO_DATE, active_only: true });
          if (r.items[0]) setRoute(await api.getRoute(r.items[0].route_id));
          if (!alert.assigned_doctor_id && alert.status === "dispatched") await loadDoctors(c.patrol_car.patrol_car_id, 60);
        }
      } catch (e) { err(e); }
    })();
  }, [alert.alert_id, alert.assigned_doctor_id, alert.status, loadDoctors]);

  async function findCars() {
    setBusy(true);
    try {
      const list = await api.proposeDispatches(alert.alert_id, 3);
      setProposals(list);
      if (list.length === 0) toast.warning("No patrol car is free right now.");
    } catch (e) { err(e); } finally { setBusy(false); }
  }

  async function confirm(d: DispatchRead) {
    if (!window.confirm(`Send ${d.patrol_car.plate_number} to ${name(alert.patient_id)}? The crew get the address, urgency and phone number only.`)) return;
    setBusy(true);
    try {
      const r = await api.updateDispatch(d.dispatch_id, "confirmed");
      setResult(r);
      setRoute(r.route ?? null);
      setProposals(await api.listDispatches(alert.alert_id));
      await loadDoctors(d.patrol_car.patrol_car_id, duration);
      toast.success(`${d.patrol_car.plate_number} dispatched`);
      onChange();
    } catch (e) { err(e); } finally { setBusy(false); }
  }

  async function showMoves() {
    if (!route) return;
    try { setMoves(await api.listReassignmentProposals({ route_id: route.route_id })); } catch (e) { err(e); }
  }
  async function move(appointment_id: number, to: number, plate: string) {
    setBusy(true);
    try {
      const r = await api.reassignVisit(appointment_id, to);
      toast.success(`Visit #${appointment_id} moved to ${plate} · ${r.notifications_sent} notifications sent`);
      await showMoves();
      const rr = await api.listRoutes({ patrol_car_id: route!.patrol_car_id, route_date: DEMO_DATE, active_only: true });
      if (rr.items[0]) setRoute(await api.getRoute(rr.items[0].route_id));
    } catch (e) { err(e); } finally { setBusy(false); }
  }

  async function assign(doctor_id: number, doctorName: string, toMove: number) {
    if (!confirmed) return;
    if (toMove > 0 && !window.confirm(`${doctorName} has ${toMove} booking(s) in this time. They will be moved to another time and the patients notified. Continue?`)) return;
    setBusy(true);
    try {
      const r = await api.assignUrgentDoctor(alert.alert_id, { doctor_id, patrol_car_id: confirmed.patrol_car.patrol_car_id, duration_minutes: duration });
      setAssigned(r);
      setDoctors(null);
      toast.success(`${r.doctor.full_name} assigned`);
      onChange();
    } catch (e) { err(e); } finally { setBusy(false); }
  }

  async function close(status: "resolved" | "cancelled") {
    if (!window.confirm(status === "resolved" ? "Mark this emergency as resolved?" : "Cancel this alert? (e.g. a false alarm)")) return;
    try { await api.updateAlert(alert.alert_id, { status }); toast.success(`Alert ${status}`); onChange(); } catch (e) { err(e); }
  }
  async function regrade(level: UrgencyLevel) {
    try { await api.updateAlert(alert.alert_id, { urgency_level: level }); onChange(); } catch (e) { err(e); }
  }

  const [lon, lat] = alert.location.geometry.coordinates as number[];
  // Map: only the cars that matter for this alert (the sent one, or the proposals), labelled like the table.
  const onMap = confirmed ? [confirmed] : proposals.filter((d) => d.status === "proposed");
  const shownCars = cars && onMap.length
    ? { ...cars, features: cars.features.filter((f) => onMap.some((d) => d.patrol_car.patrol_car_id === f.properties?.patrol_car_id)) }
    : cars;
  const carLabels = Object.fromEntries(onMap.map((d) => [d.patrol_car.patrol_car_id,
    confirmed ? `🚑 ${d.patrol_car.plate_number} · sent` : `${d.proposal_rank} · ${d.patrol_car.plate_number} · ${Math.round(d.est_minutes)} min`]));
  const delayed = result?.delayed_appointments ?? [];

  return (
    <div className="grid grid-cols-[1fr_380px] gap-5">
      <div className="space-y-4">
        {/* the alert */}
        <section className="space-y-2 rounded-lg border p-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold">#{alert.alert_id} · {name(alert.patient_id)}</h2>
            <UrgencyBadge level={alert.urgency_level} />
            <StatusBadge value={alert.status === "open" ? "pending" : alert.status === "dispatched" ? "en_route" : "done"} label={alert.status} />
          </div>
          <p>{alert.description}</p>
          <div className="text-muted-foreground">
            📍 {alert.location.address ?? "Point on the map"} · reported {fmtDateTime(alert.reported_at)}
            {alert.caller_name && <> · 📞 {alert.caller_name} ({alert.caller_relationship === "self" ? "the patient" : alert.caller_relationship})</>}
          </div>
          {open && (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              {alert.status === "open" && (
                <label className="flex items-center gap-1 text-xs">Re-grade
                  <select className="rounded-md border px-1 py-0.5" value={alert.urgency_level} onChange={(e) => regrade(Number(e.target.value) as UrgencyLevel)}>
                    {([1, 2, 3] as UrgencyLevel[]).map((u) => <option key={u} value={u}>{URGENCY[u]}</option>)}
                  </select>
                </label>
              )}
              <Button size="sm" variant="ghost" onClick={() => close("cancelled")}>Cancel alert (false alarm)</Button>
            </div>
          )}
        </section>

        {/* step 1: nearest cars (RT-006) */}
        <section className="space-y-2 rounded-lg border p-4 text-sm">
          <h3 className="font-semibold">1. Nearest patrol cars (by road)</h3>
          {alert.urgency_level === 3 && alert.status === "open" && <p className="text-xs text-[var(--warning)]">Normal urgency: a booked home visit may be enough.</p>}
          {alert.status === "open" && !confirmed && (
            <Button size="sm" disabled={busy} onClick={findCars}>{proposals.length ? "Search again" : "Find nearest cars"}</Button>
          )}
          {proposals.length > 0 && (
            <table className="w-full">
              <thead className="border-b text-left text-muted-foreground">
                <tr><th className="py-1.5">#</th><th>Car</th><th>By road</th><th>Doctor on board</th><th>Status</th><th /></tr>
              </thead>
              <tbody>
                {proposals.map((d) => (
                  <tr key={d.dispatch_id} className="border-b">
                    <td className="py-1.5">{d.proposal_rank}</td>
                    <td>🚑 {d.patrol_car.plate_number}</td>
                    <td><b>{Math.round(d.est_minutes)} min</b></td>
                    <td>{d.doctor_id ? `🩺 ${doctor(d.doctor_id)}` : "–"}</td>
                    <td><StatusBadge value={d.status === "proposed" ? "requested" : d.status === "rejected" ? "cancelled" : "confirmed"} label={d.status} /></td>
                    <td className="text-right">{d.status === "proposed" && <Button size="sm" disabled={busy} onClick={() => confirm(d)}>Send this car</Button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="text-xs text-muted-foreground">Cars that already carry a doctor come first. The crew get only the location, urgency and phone number.</p>
        </section>

        {/* step 2: new route and delayed visits (RT-007) */}
        {confirmed && (
          <section className="space-y-2 rounded-lg border p-4 text-sm">
            <h3 className="font-semibold">2. {confirmed.patrol_car.plate_number}&apos;s new route</h3>
            {route && <p className="text-muted-foreground">Version {route.version} ({route.reason}) · emergency stop ETA <b>{fmtTime(route.stops.find((s) => s.alert_id === alert.alert_id)?.eta)}</b> · {route.distance_km} km</p>}
            {result && (delayed.length === 0 ? <p>No other visits are delayed.</p> : (
              <>
                <table className="w-full">
                  <thead className="border-b text-left text-muted-foreground"><tr><th className="py-1.5">Delayed visit</th><th>Patient</th><th>Arrival</th><th>Late by</th><th /></tr></thead>
                  <tbody>
                    {delayed.map((x) => (
                      <tr key={x.appointment.appointment_id} className="border-b">
                        <td className="py-1.5">#{x.appointment.appointment_id} · booked {fmtTime(x.appointment.scheduled_start)}</td>
                        <td>{name(x.appointment.patient_id)}</td>
                        <td>{fmtTime(x.previous_eta)} → <b>{fmtTime(x.new_eta)}</b></td>
                        <td className={x.exceeds_threshold ? "font-semibold text-[var(--danger)]" : ""}>+{Math.round(x.delay_minutes)} min</td>
                        <td>{x.exceeds_threshold && <StatusBadge value="stale" label="patient notified" />}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {delayed.some((x) => x.exceeds_threshold) && !moves && <Button size="sm" variant="outline" onClick={showMoves}>Find another car for delayed visits</Button>}
              </>
            ))}
            {moves && <ReassignmentTable proposals={moves} name={name} doctor={doctor} busy={busy} onMove={move} />}
          </section>
        )}

        {/* step 3: the doctor (GFR-013) */}
        {confirmed && (
          <section className="space-y-2 rounded-lg border p-4 text-sm">
            <h3 className="font-semibold">3. Doctor</h3>
            {alert.assigned_doctor_id && !assigned && <p>✅ 🩺 {doctor(alert.assigned_doctor_id)} assigned · urgent visit #{alert.appointment_id}</p>}
            {assigned && (
              <div className="space-y-1 rounded-md bg-[var(--success-bg)] p-3">
                <div>✅ <b>{assigned.doctor.full_name}</b> goes with 🚑 {confirmed.patrol_car.plate_number}</div>
                <div>Urgent home visit #{assigned.urgent_appointment.appointment_id} · {fmtTime(assigned.urgent_appointment.scheduled_start)}–{fmtTime(assigned.urgent_appointment.scheduled_end)} · triage {assigned.urgent_appointment.triage_level}</div>
                {assigned.moved.length > 0 && <div>Moved bookings: {assigned.moved.map((m) => `#${m.appointment_id} → #${m.replacement_appointment_id ?? "cancelled"}`).join(", ")}</div>}
                <div className="text-muted-foreground">{assigned.notifications_sent} notifications sent (doctor, crew, moved patients)</div>
              </div>
            )}
            {doctors && !alert.assigned_doctor_id && (
              <>
                <label className="flex items-center gap-2 text-xs">Expected time with the patient
                  <select className="rounded-md border px-1 py-0.5" value={duration} onChange={(e) => { setDuration(Number(e.target.value)); loadDoctors(confirmed.patrol_car.patrol_car_id, Number(e.target.value)); }}>
                    {[30, 60, 90].map((m) => <option key={m} value={m}>{m} min</option>)}
                  </select>
                  <span className="text-muted-foreground">{fmtTime(doctors.starts_at)}–{fmtTime(doctors.ends_at)}</span>
                </label>
                {doctors.candidates.length === 0 && <p className="text-[var(--danger)]">{doctors.no_match_reason ?? "No doctor is free."}</p>}
                <table className="w-full">
                  <tbody>
                    {doctors.candidates.map((c) => (
                      <tr key={c.doctor.doctor_id} className="border-b">
                        <td className="py-1.5">{c.rank}. <b>{c.doctor.full_name}</b> <span className="text-muted-foreground">{c.doctor.specialty_code}</span></td>
                        <td>
                          {c.rides_in_car ? <StatusBadge value="on_visit" label="🩺 already in this car" />
                            : c.free_now ? <StatusBadge value="idle" label="free now" />
                            : <StatusBadge value="pending" label={`${c.bookings_to_move.length} booking(s) to move`} />}
                        </td>
                        <td className="text-right">
                          <Button size="sm" variant={c.rank === 1 ? "default" : "outline"} disabled={busy}
                            onClick={() => assign(c.doctor.doctor_id, c.doctor.full_name, c.bookings_to_move.length)}>Assign</Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
          </section>
        )}

        {/* step 4: close the emergency once the patient has been seen */}
        {alert.status === "dispatched" && (
          <section className="space-y-2 rounded-lg border border-[var(--brand-primary)] p-4 text-sm">
            <h3 className="font-semibold">4. Finish</h3>
            <p className="text-muted-foreground">
              {alert.assigned_doctor_id || assigned ? "When the doctor has seen the patient, close the emergency." : "Assign a doctor first (step 3), then close the emergency after the visit."}
            </p>
            <Button className="w-full" onClick={() => close("resolved")}>✓ Mark emergency resolved</Button>
          </section>
        )}
      </div>

      <div className="space-y-2">
        <MapView cars={shownCars} carLabels={carLabels} route={route} points={[{ id: `alert-${alert.alert_id}`, lon, lat, label: `🚨 #${alert.alert_id} ${name(alert.patient_id)}`, color: "#C62828" }]} height={520} />
        <p className="text-xs text-muted-foreground">
          Red dot: the patient. {confirmed ? "The car that was sent" : proposals.length ? "Only the proposed cars, numbered as in the table" : "All patrol cars"}. Line: the car&apos;s route after dispatch.
        </p>
      </div>
    </div>
  );
}

// =====================================================================================
// Car unavailable → move its visits (RT-009, RT-010)
// =====================================================================================
const REASONS = ["Breakdown", "Accident", "Crew member sick", "Maintenance"];

function CarsDown({ name, doctor }: { name: (id: number) => string; doctor: (id: number) => string }) {
  const [cars, setCars] = useState<PatrolCarRead[]>([]);
  const [windows, setWindows] = useState<ResourceUnavailabilityRead[]>([]);
  const [carId, setCarId] = useState<number | "">("");
  const [from, setFrom] = useState("09:40");
  const [to, setTo] = useState("18:00");
  const [reason, setReason] = useState("");
  const [created, setCreated] = useState<ResourceUnavailabilityCreated | null>(null);
  const [focus, setFocus] = useState<number | "">("");
  const [proposals, setProposals] = useState<ReassignmentProposal[]>([]);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setCars((await api.listPatrolCars()).items);
      setWindows((await api.listUnavailabilities({ resource_type: "patrol_car" })).items);
    } catch (e) { err(e); }
  }, []);
  const loadProposals = useCallback(async (id: number | "") => {
    if (!id) return setProposals([]);
    try { setProposals(await api.listReassignmentProposals({ patrol_car_id: id })); } catch (e) { err(e); }
  }, []);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- load on open
  useEffect(() => { load(); }, [load]);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- reload when the car changes
  useEffect(() => { loadProposals(focus); }, [focus, loadProposals]);

  const plate = (id: number) => cars.find((c) => c.patrol_car_id === id)?.plate_number ?? `Car #${id}`;
  // only cars marked unavailable have visits to move (the backend lists visits inside their windows)
  const downIds = [...new Set(windows.map((w) => w.resource_id))];
  // eslint-disable-next-line react-hooks/set-state-in-effect -- pick the first unavailable car once loaded
  useEffect(() => { if (focus === "" && downIds.length) setFocus(downIds[0]); }, [focus, downIds.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps

  async function save() {
    if (!carId) return;
    setBusy(true);
    try {
      const r = await api.markUnavailable({
        resource_type: "patrol_car", resource_id: carId, starts_at: tpeIso(DEMO_DATE, from), ends_at: tpeIso(DEMO_DATE, to),
        reason: reason.trim(),
      });
      setCreated(r);
      setFocus(carId);
      await load();
      await loadProposals(carId);
      toast.success(`${plate(carId)} marked unavailable · ${r.affected_appointments.length} visit(s) affected`);
    } catch (e) { err(e); } finally { setBusy(false); }
  }
  async function undo(w: ResourceUnavailabilityRead) {
    if (!window.confirm(`Cancel this unavailability for ${plate(w.resource_id)}?`)) return;
    try { await api.cancelUnavailability(w.unavailability_id); await load(); toast.success("Cancelled"); } catch (e) { err(e); }
  }
  async function move(appointment_id: number, toCar: number, toPlate: string) {
    setBusy(true);
    try {
      const r = await api.reassignVisit(appointment_id, toCar);
      toast.success(`Visit #${appointment_id} moved to ${toPlate} · ${r.notifications_sent} notifications sent`);
      await loadProposals(focus);
    } catch (e) { err(e); } finally { setBusy(false); }
  }

  return (
    <div className="grid grid-cols-[380px_1fr] gap-6">
      <div className="space-y-4">
        <section className="space-y-3 rounded-lg border p-4 text-sm">
          <h3 className="font-semibold">Mark a car unavailable</h3>
          <label className="block space-y-1"><span>Patrol car *</span>
            <select className={input} value={carId} onChange={(e) => setCarId(e.target.value ? Number(e.target.value) : "")}>
              <option value="">Choose…</option>
              {cars.map((c) => <option key={c.patrol_car_id} value={c.patrol_car_id}>🚑 {c.plate_number} · {c.status.replace("_", " ")}</option>)}
            </select>
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label className="space-y-1"><span>From ({DEMO_DATE})</span><input type="time" className={input} value={from} onChange={(e) => setFrom(e.target.value)} /></label>
            <label className="space-y-1"><span>To</span><input type="time" className={input} value={to} onChange={(e) => setTo(e.target.value)} /></label>
          </div>
          <label className="block space-y-1"><span>Reason *</span>
            <input className={input} value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          <div className="flex flex-wrap gap-1">
            {REASONS.map((r) => <Button key={r} size="xs" variant="outline" onClick={() => setReason(reason.trim() ? `${r}: ${reason.trim()}` : r)}>{r}</Button>)}
          </div>
          {!reason.trim() && <p className="text-xs text-muted-foreground">Type the reason, or tap one above and add details.</p>}
          {to <= from && <p className="text-xs text-[var(--danger)]">The end must be after the start.</p>}
          <Button className="w-full" disabled={busy || !carId || to <= from || !reason.trim()} onClick={save}>Mark unavailable</Button>
          {created && (
            <div className="rounded-md bg-[var(--warning-bg)] p-2 text-xs">
              {created.affected_appointments.length === 0 ? "No visits in this window." : <>{created.affected_appointments.length} visit(s) in this window: move them on the right. Visits no car can take were offered other times.</>}
            </div>
          )}
        </section>

        <section className="space-y-2 rounded-lg border p-4 text-sm">
          <h3 className="font-semibold">Unavailable now and later</h3>
          {windows.length === 0 && <p className="text-muted-foreground">None.</p>}
          {windows.map((w) => (
            <div key={w.unavailability_id} className="flex items-start justify-between gap-2 border-b pb-2">
              <div>
                <b>🚑 {plate(w.resource_id)}</b> · {fmtDateTime(w.starts_at)}–{fmtTime(w.ends_at)}
                <div className="text-xs text-muted-foreground">{w.reason}</div>
              </div>
              <Button size="sm" variant="ghost" onClick={() => undo(w)}>Cancel</Button>
            </div>
          ))}
        </section>
      </div>

      <section className="space-y-3 rounded-lg border p-4 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="font-semibold">Move visits to another car</h3>
          {downIds.length > 0 && (
            <select className="rounded-md border px-2 py-1" value={focus} onChange={(e) => setFocus(e.target.value ? Number(e.target.value) : "")}>
              {downIds.map((id) => <option key={id} value={id}>visits of 🚑 {plate(id)} (unavailable)</option>)}
            </select>
          )}
        </div>
        <p className="text-xs text-muted-foreground">Only cars marked unavailable are listed: their visits inside the unavailable time need another car. Other cars must cover the same area then and be free. The doctor moves with the visit. Ranked by extra driving.</p>
        {downIds.length === 0 ? (
          <p className="text-muted-foreground">No car is unavailable, so there is nothing to move.</p>
        ) : proposals.length === 0 ? (
          <p className="text-muted-foreground">✅ No booked visits fall in 🚑 {focus ? plate(focus) : ""}&apos;s unavailable time. Nothing to move.</p>
        ) : (
          <ReassignmentTable proposals={proposals} name={name} doctor={doctor} busy={busy} onMove={move} />
        )}
      </section>
    </div>
  );
}

// =====================================================================================
// SY-001: every change to the plan, old vs new
// =====================================================================================
const TRIGGER: Record<string, string> = {
  traffic: "🐢 Traffic", alert: "🚨 Emergency (car or doctor)", urgent_case: "🩺 Doctor to emergency", doctor_unavailable: "🩺 Doctor unavailable",
  car_unavailable: "🔧 Car unavailable / reassigned", manual: "✍️ Manual",
};

type Plan = Record<string, unknown> | null | undefined;
/** What happened, in words: the backend logs both emergency steps as `alert`, so look at the plan itself. */
function changeTitle(c: PlanChangeRead) {
  const n = (c.new_plan ?? {}) as Record<string, unknown>;
  if (c.trigger_type === "alert" && "urgent_appointment_id" in n) return "🩺 Doctor assigned to emergency";
  if (c.trigger_type === "alert") return "🚨 Car sent to emergency";
  return TRIGGER[c.trigger_type] ?? c.trigger_type;
}
function refLabel(ref?: string | null) {
  if (!ref) return "";
  const [kind, id] = ref.split(":");
  const names: Record<string, string> = { emergency_alert: "Alert", traffic_event: "Road report", resource_unavailability: "Unavailability", appointment: "Visit", route: "Route" };
  if (kind === "tdx") return "Live traffic (TDX)";
  return names[kind] ? `${names[kind]} #${id}` : ref;
}
const FIELD: Record<string, string> = {
  doctor_id: "Doctor", patrol_car_id: "Patrol car", route_id: "Route", dispatch_id: "Dispatch", proposals: "Cars proposed (dispatch #)",
  bookings: "Bookings in the way", moved: "Bookings moved", delayed: "Visits delayed", delayed_visits: "Visits delayed",
  urgent_appointment_id: "Urgent visit", doctor_was_in_car: "Doctor already in the car", appointments: "Visits affected",
  patients_notified: "Patients notified", starts_at: "From", ends_at: "Until", reason: "Reason", status: "Status",
};
const ID_FIELDS = new Set(["route_id", "dispatch_id", "urgent_appointment_id", "unavailability_id", "change_id"]);

/** Before / after as a short list of labelled values, never raw JSON. */
function PlanList({ plan, names, other }: { plan: Plan; names: { car: (id: number) => string; doctor: (id: number) => string }; other: Plan }) {
  if (!plan || Object.keys(plan).length === 0) return <p className="text-muted-foreground">Nothing before this change.</p>;
  const show = (k: string, v: unknown): string => {
    if (v === null || v === undefined) return "—";
    if (typeof v === "boolean") return v ? "yes" : "no";
    if (k === "patrol_car_id" && typeof v === "number") return names.car(v);
    if (k === "doctor_id" && typeof v === "number") return names.doctor(v);
    if (ID_FIELDS.has(k) && typeof v === "number") return `#${v}`;
    if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T/.test(v)) return fmtDateTime(v);
    if (Array.isArray(v)) {
      if (v.length === 0) return "none";
      if (v.every((x) => typeof x === "number" || typeof x === "string")) return v.map((x) => (typeof x === "number" ? `#${x}` : x)).join(", ");
      return `${v.length} item(s)`;
    }
    if (typeof v === "object") return `${Object.keys(v as object).length} detail(s)`;
    return String(v);
  };
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
      {Object.entries(plan).map(([k, v]) => {
        const changed = other && JSON.stringify(other[k]) !== JSON.stringify(v);
        return (
          <div key={k} className="contents">
            <dt className="text-muted-foreground">{FIELD[k] ?? k.replaceAll("_", " ")}</dt>
            <dd className={changed ? "font-semibold" : ""}>{show(k, v)}</dd>
          </div>
        );
      })}
    </dl>
  );
}

function ChangeLog() {
  const [rows, setRows] = useState<PlanChangeRead[]>([]);
  const [carList, setCarList] = useState<PatrolCarRead[]>([]);
  const [docList, setDocList] = useState<DoctorRead[]>([]);
  useEffect(() => {
    api.listPatrolCars().then((p) => setCarList(p.items)).catch(() => {});
    api.listDoctors().then((p) => setDocList(p.items)).catch(() => {});
  }, []);
  const names = {
    car: (id: number) => `🚑 ${carList.find((c) => c.patrol_car_id === id)?.plate_number ?? `car #${id}`}`,
    doctor: (id: number) => docList.find((d) => d.doctor_id === id)?.full_name ?? `doctor #${id}`,
  };
  const [trigger, setTrigger] = useState<PlanTrigger | "">("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  useEffect(() => {
    api.listPlanChanges({
      trigger_type: trigger || undefined,
      changed_from: from ? tpeIso(from, "00:00") : undefined,
      changed_before: to ? tpeIso(nextDay(to), "00:00") : undefined,
    }).then((p) => setRows(p.items)).catch(err);
  }, [trigger, from, to]);
  return (
    <div className="max-w-5xl space-y-2">
      <div className="flex flex-wrap items-end gap-3 text-sm">
        <label className="space-y-1"><div className="font-medium">What changed</div>
          <select className="rounded-md border px-2 py-1.5" value={trigger} onChange={(e) => setTrigger(e.target.value as PlanTrigger | "")}>
            <option value="">Everything</option>
            {Object.entries(TRIGGER).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label className="space-y-1"><div className="font-medium">From</div><input type="date" className="rounded-md border px-2 py-1.5" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
        <label className="space-y-1"><div className="font-medium">To</div><input type="date" className="rounded-md border px-2 py-1.5" value={to} onChange={(e) => setTo(e.target.value)} /></label>
        {(trigger || from || to) && <Button size="sm" variant="ghost" onClick={() => { setTrigger(""); setFrom(""); setTo(""); }}>Clear</Button>}
      </div>
      <p className="text-sm text-muted-foreground">{rows.length} change(s), newest first. Click a row to see the plan before and after; changed values are in bold.</p>
      {rows.map((c) => (
        <details key={c.change_id} className="rounded-lg border text-sm">
          <summary className="flex cursor-pointer flex-wrap items-center gap-3 px-3 py-2">
            <span className="w-28 text-muted-foreground">{fmtDateTime(c.changed_at)}</span>
            <span className="w-64 font-medium">{changeTitle(c)}</span>
            <span className="text-xs text-muted-foreground">{refLabel(c.trigger_ref)}</span>
            <span className="ml-auto text-xs text-muted-foreground">{c.approved_by ? (c.approved_by === 1 ? "by admin" : `by user #${c.approved_by}`) : "automatic"}</span>
          </summary>
          <div className="grid grid-cols-2 gap-3 border-t p-3">
            <div className="rounded bg-neutral-50 p-3"><div className="mb-2 text-xs font-semibold uppercase">Before</div><PlanList plan={c.old_plan as Plan} other={c.new_plan as Plan} names={names} /></div>
            <div className="rounded bg-[var(--brand-primary-soft)] p-3"><div className="mb-2 text-xs font-semibold uppercase">After</div><PlanList plan={c.new_plan as Plan} other={c.old_plan as Plan} names={names} /></div>
          </div>
        </details>
      ))}
    </div>
  );
}
