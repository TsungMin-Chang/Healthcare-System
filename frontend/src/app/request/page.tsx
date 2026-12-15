"use client";
// Request care → see every feasible option → book one.
// PAT-002 (request), GFR-007..GFR-010 (graph search for options + alternatives), GFR-011 (booking, re-checked in PostgreSQL).
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { GraphLegend, GraphView, type GLink, type GNode } from "@/components/graph";
import { ShowGraph } from "@/components/graph/show-graph";
import { useAuth } from "@/components/layout/role-provider";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import type { AppointmentRead, BookingOption, BookingOptionList, CareRequestRead, PatientRead } from "@/lib/types";
import { BOOKING_HORIZON_END, DEMO_DATE, TODAY } from "@/mocks/data";
import { CARE_TYPES, HOME_VISIT, HOSPITAL_ADDRESS, careLabel, isHomeVisit, isRemote } from "@/lib/modality";
import type { Modality } from "@/lib/types";
import { fmtDate, fmtTime } from "@/lib/time";

const hhmm = (iso: string) => fmtTime(iso);
const REASON: Record<string, string> = {
  other_time_same_doctor: "Same doctor, another time",
  other_doctor_same_time: "Another doctor, same time",
  other_time_other_doctor: "Another doctor and time",
};

type Booked = AppointmentRead & { video_link?: string | null }; // video_link is new in the v3 API

export default function RequestPage() {
  const { user } = useAuth();
  const isPatient = user?.role === "patient";
  const myPatientId = user?.patient_id ?? 1;

  // ---- step 1: the request form
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [patientId, setPatientId] = useState<number>(1);
  const [modality, setModality] = useState<Modality>(HOME_VISIT);
  const [date, setDate] = useState(DEMO_DATE);
  const [from, setFrom] = useState("10:00");
  const [to, setTo] = useState("12:00");
  const [specialty, setSpecialty] = useState("");
  const [specialties, setSpecialties] = useState<api.Specialty[]>([]);
  const [emergencyPhone, setEmergencyPhone] = useState("");
  const [showGraph, setShowGraph] = useState(false);
  const [notes, setNotes] = useState("");

  // ---- step 2 + 3
  const [request, setRequest] = useState<CareRequestRead | null>(null);
  const [result, setResult] = useState<BookingOptionList | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [taken, setTaken] = useState<string[]>([]); // options rejected as double-booked
  const [booking, setBooking] = useState<string | null>(null);
  const [booked, setBooked] = useState<Booked | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.listPatients().then((p) => setPatients(p.items)).catch(() => {});
    api.listSpecialties().then(setSpecialties).catch(() => {});
    api.getEmergencyContact().then((c) => setEmergencyPhone(c.phone)).catch(() => {});
  }, []);

  // PAT-002: the window must be inside the next 14 days, and end after it starts.
  const dateProblem =
    date < TODAY ? "That date has already passed." :
    date > BOOKING_HORIZON_END ? `You can book up to 14 days ahead (until ${BOOKING_HORIZON_END}).` :
    from >= to ? "The end time must be after the start time." : "";

  const search = async () => {
    setLoading(true);
    try {
      const req = await api.createCareRequest({
        patient_id: isPatient ? myPatientId : patientId,
        modality,
        window_start: `${date}T${from}:00+08:00`,
        window_end: `${date}T${to}:00+08:00`,
        specialty_code: specialty || null,
        notes: notes || null,
      });
      setRequest(req);
      setResult(await api.getBookingOptions(req.request_id));
      setSelected(null);
      setTaken([]);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const book = async (o: BookingOption) => {
    if (!request) return;
    setBooking(o.option_id);
    try {
      const appt = await api.bookAppointment({
        care_request_id: request.request_id,
        doctor_id: o.doctor.doctor_id,
        slot_id: o.slot.slot_id,
        patrol_car_id: o.patrol_car?.patrol_car_id ?? null,
      });
      setBooked(appt);
      toast.success("Appointment booked");
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        // GFR-011: the graph said free, PostgreSQL said no. Keep the user moving.
        setTaken((t) => [...t, o.option_id]);
        toast.error("Someone just took that slot. Please pick another option.", { description: e.message });
      } else toast.error((e as Error).message);
    } finally {
      setBooking(null);
    }
  };

  const reset = () => { setRequest(null); setResult(null); setBooked(null); setSelected(null); setTaken([]); setShowGraph(false); };

  // Graph of the options: patient ← doctor → slot → car. Highlights the selected row.
  const graph = useMemo(() => {
    if (!result || !request) return { nodes: [] as GNode[], links: [] as GLink[] };
    const nodes = new Map<string, GNode>();
    const links: GLink[] = [];
    const sel = result.options.find((o) => o.option_id === selected);
    const pid = `Patient:${request.patient_id}`;
    nodes.set(pid, { id: pid, label: "Patient", name: `Patient #${request.patient_id}`, highlight: !!sel });
    for (const o of result.options) {
      const on = o.option_id === selected;
      const d = `Doctor:${o.doctor.doctor_id}`, s = `TimeSlot:${o.slot.slot_id}`;
      nodes.set(d, { id: d, label: "Doctor", name: o.doctor.full_name, highlight: on || nodes.get(d)?.highlight });
      nodes.set(s, { id: s, label: "TimeSlot", name: hhmm(o.slot.starts_at), highlight: on });
      links.push({ source: d, target: s, type: "HAS_SLOT", highlight: on });
      if (!links.some((l) => l.source === d && l.target === pid))
        links.push({ source: d, target: pid, type: o.previous_doctor ? "TREATED" : "PRACTICES_IN patient's area", highlight: on });
      if (o.patrol_car) {
        const c = `PatrolCar:${o.patrol_car.patrol_car_id}`;
        nodes.set(c, { id: c, label: "PatrolCar", name: o.patrol_car.plate_number, highlight: on || nodes.get(c)?.highlight });
        links.push({ source: s, target: c, type: "car available", highlight: on });
      }
    }
    for (const l of links) l.highlight = l.highlight || false;
    return { nodes: [...nodes.values()], links };
  }, [result, request, selected]);

  // ---------- step 3: booked ----------
  if (booked)
    return (
      <div className="max-w-xl space-y-4">
        <h1 className="text-2xl font-semibold">Appointment booked ✅</h1>
        <div className="space-y-1 rounded-lg border p-4 text-sm">
          <div><b>Appointment</b> #{booked.appointment_id} · <StatusBadge value={booked.status} /></div>
          <div><b>Doctor</b> {booked.doctor.full_name}</div>
          <div><b>When</b> {fmtDate(booked.scheduled_start)} {hhmm(booked.scheduled_start)}–{hhmm(booked.scheduled_end)}</div>
          <div><b>Type</b> {careLabel(booked.modality)}</div>
          {booked.patrol_car && !isPatient && <div><b>Patrol car</b> {booked.patrol_car.plate_number}</div>}
          {!isRemote(booked.modality) && <div><b>Where</b> {booked.modality === "Hospital" ? HOSPITAL_ADDRESS : booked.location.address}</div>}
        </div>
        {booked.video_link && (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-[var(--info-border)] bg-[var(--info-bg)] p-4 text-sm">
            <span>📹 <b>Video call</b>: join at the appointment time</span>
            <a href={booked.video_link} target="_blank" rel="noreferrer" className="rounded-md bg-[var(--brand-primary)] px-3 py-1.5 font-medium text-white hover:bg-[var(--brand-primary-hover)]">Join video call</a>
            <span className="break-all font-mono text-xs text-muted-foreground">{booked.video_link}</span>
          </div>
        )}
        <div className="flex gap-2">
          <Button onClick={reset}>New request</Button>
        </div>
        {!isPatient && <ShowGraph type="appointment" id={booked.appointment_id} label="Show this appointment in the graph" />}
      </div>
    );

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{isPatient ? "Request care" : "Book for a patient"}</h1>

      {/* ---------- step 1: form ---------- */}
      <section className="grid max-w-3xl grid-cols-2 gap-4 rounded-lg border p-4 text-sm">
        <label className="space-y-1">
          <span className="font-medium">Patient</span>
          {isPatient ? (
            <div className="rounded-md border bg-[var(--muted)] px-2 py-1.5">#{myPatientId} (you)</div>
          ) : (
            <select className="w-full rounded-md border px-2 py-1.5" value={patientId} onChange={(e) => setPatientId(Number(e.target.value))}>
              {patients.map((p) => <option key={p.patient_id} value={p.patient_id}>#{p.patient_id} {p.full_name}</option>)}
            </select>
          )}
        </label>
        <div className="space-y-1">
          <span className="font-medium">Type of care</span>
          <div className="flex flex-wrap gap-2">
            {CARE_TYPES.map((t) => (
              <Button key={t.value} size="sm" variant={modality === t.value ? "default" : "outline"} onClick={() => setModality(t.value)}>
                {t.icon} {t.label}
              </Button>
            ))}
          </div>
          <span className="text-xs text-muted-foreground">{CARE_TYPES.find((t) => t.value === modality)?.patientHint}</span>
        </div>
        <label className="space-y-1">
          <span className="font-medium">Date</span>
          <input type="date" min={TODAY} max={BOOKING_HORIZON_END} className={`w-full rounded-md border px-2 py-1.5 ${dateProblem ? "border-[var(--danger)]" : ""}`} value={date} onChange={(e) => setDate(e.target.value)} />
          <span className="text-xs text-muted-foreground">You can book up to 14 days ahead.</span>
        </label>
        <div className="space-y-1">
          <span className="font-medium">Time window</span>
          <div className="flex items-center gap-2">
            <input type="time" className="rounded-md border px-2 py-1.5" value={from} onChange={(e) => setFrom(e.target.value)} />
            to
            <input type="time" className="rounded-md border px-2 py-1.5" value={to} onChange={(e) => setTo(e.target.value)} />
          </div>
        </div>
        <label className="space-y-1">
          <span className="font-medium">Department *</span>
          <select className={`w-full rounded-md border px-2 py-1.5 ${specialty ? "" : "text-muted-foreground"}`} value={specialty} onChange={(e) => setSpecialty(e.target.value)}>
            <option value="">Choose a department…</option>
            {specialties.map((sp) => <option key={sp.specialty_code} value={sp.specialty_code}>{sp.name}</option>)}
          </select>
          <span className="text-xs text-muted-foreground">Not sure? Choose Family medicine.</span>
        </label>
        <label className="space-y-1">
          <span className="font-medium">Notes (optional)</span>
          <input className="w-full rounded-md border px-2 py-1.5" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. follow-up on cough" />
        </label>
        <div className="col-span-2">
          {dateProblem && <p className="mb-2 text-sm text-[var(--danger)]">{dateProblem}</p>}
          <Button onClick={search} disabled={loading || !!dateProblem || !specialty}>{loading ? "Searching…" : "Find options"}</Button>
          <span className="ml-3 text-xs text-muted-foreground">
            {isPatient
              ? <>Emergency? Call the hospital at <b className="text-[var(--danger)]">{emergencyPhone || "the emergency number"}</b>; staff will send a car with a doctor.</>
              : "Emergencies phoned in by patients go through the emergency alert instead."}
          </span>
        </div>
      </section>

      {/* ---------- step 2: options ---------- */}
      {result && (
        <section className="space-y-3">
          <div className="flex items-center gap-3">
            <h2 className="text-lg font-semibold">{result.options.length} options</h2>
            {result.graph_may_be_stale && <StatusBadge value="stale" label="graph may be out of date" />}
          </div>
          {result.no_match_reason && <p className="text-sm text-red-600">{result.no_match_reason}</p>}

          <div className={`grid grid-cols-1 gap-6 ${!isPatient && showGraph ? "xl:grid-cols-[1fr_440px]" : ""}`}>
            <table className="w-full text-sm">
              <thead className="border-b text-left text-muted-foreground">
                <tr><th className="py-2">#</th><th>Match</th><th>Doctor</th><th>Time</th>{isHomeVisit(modality) && !isPatient && <th>Patrol car</th>}<th /></tr>
              </thead>
              <tbody>
                {result.options.map((o) => {
                  const isTaken = taken.includes(o.option_id);
                  return (
                    <tr
                      key={o.option_id}
                      onMouseEnter={() => setSelected(o.option_id)}
                      className={`border-b ${selected === o.option_id ? "bg-neutral-50" : ""} ${isTaken ? "opacity-40" : ""}`}
                    >
                      <td className="py-3">{o.rank}</td>
                      <td>
                        <StatusBadge value={o.kind} label={o.kind === "as_requested" ? "as requested" : "alternative"} />
                        {o.alternative_reason && <div className="mt-1 text-xs text-muted-foreground">{REASON[o.alternative_reason]}</div>}
                      </td>
                      <td>
                        {o.doctor.full_name}
                        <div className="text-xs text-muted-foreground">
                          {o.doctor.specialty_code}{o.previous_doctor && " · ⭐ seen this patient before"}
                        </div>
                      </td>
                      <td>{hhmm(o.slot.starts_at)}–{hhmm(o.slot.ends_at)}</td>
                      {isHomeVisit(modality) && !isPatient && (
                        <td>{o.patrol_car ? <>{o.patrol_car.plate_number} <StatusBadge value={o.patrol_car.status} /></> : "–"}</td>
                      )}
                      <td className="text-right">
                        {isTaken ? (
                          <span className="text-xs text-red-600">Just taken</span>
                        ) : (
                          <Button size="sm" onClick={() => book(o)} disabled={booking !== null}>
                            {booking === o.option_id ? "Booking…" : "Book"}
                          </Button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>

            {/* Staff only, and only on request (v3 "Show graph"). Patients just need the list. */}
            {!isPatient && (
              <div className="space-y-2">
                <Button size="sm" variant="outline" onClick={() => setShowGraph(!showGraph)}>{showGraph ? "Hide graph" : "🕸 Show graph"}</Button>
                {showGraph && (
                  <>
                    <div className="text-sm font-medium">How the options connect <span className="font-normal text-muted-foreground">(hover a row)</span></div>
                    <GraphView nodes={graph.nodes} links={graph.links} height={380} />
                    <GraphLegend labels={["Patient", "Doctor", "TimeSlot", ...(isHomeVisit(modality) ? ["PatrolCar"] : [])]} />
                  </>
                )}
              </div>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
