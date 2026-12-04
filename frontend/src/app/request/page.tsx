"use client";
// Request care → see every feasible option → book one.
// PAT-002 (request), GFR-007..GFR-010 (graph search for options + alternatives), GFR-011 (booking, re-checked in PostgreSQL).
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { GraphLegend, GraphView, type GLink, type GNode } from "@/components/graph";
import { useRole } from "@/components/layout/role-provider";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import { DEMO_IDENTITY } from "@/lib/roles";
import type { AppointmentRead, BookingOption, BookingOptionList, CareRequestRead, PatientRead } from "@/lib/types";
import { DEMO_DATE } from "@/mocks/data";

const hhmm = (iso: string) => iso.slice(11, 16);
const REASON: Record<string, string> = {
  other_time_same_doctor: "Same doctor, another time",
  other_doctor_same_time: "Another doctor, same time",
  other_time_other_doctor: "Another doctor and time",
};

export default function RequestPage() {
  const { role } = useRole();
  const isPatient = role === "patient";

  // ---- step 1: the request form
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [patientId, setPatientId] = useState<number>(DEMO_IDENTITY.patient_id);
  const [modality, setModality] = useState<"Offline" | "Remote">("Offline");
  const [date, setDate] = useState(DEMO_DATE);
  const [from, setFrom] = useState("10:00");
  const [to, setTo] = useState("12:00");
  const [specialty, setSpecialty] = useState("");
  const [notes, setNotes] = useState("");

  // ---- step 2 + 3
  const [request, setRequest] = useState<CareRequestRead | null>(null);
  const [result, setResult] = useState<BookingOptionList | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [taken, setTaken] = useState<string[]>([]); // options rejected as double-booked
  const [booking, setBooking] = useState<string | null>(null);
  const [booked, setBooked] = useState<AppointmentRead | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.listPatients().then((p) => setPatients(p.items));
  }, []);

  const search = async () => {
    setLoading(true);
    try {
      const req = await api.createCareRequest({
        patient_id: isPatient ? DEMO_IDENTITY.patient_id : patientId,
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

  const reset = () => { setRequest(null); setResult(null); setBooked(null); setSelected(null); setTaken([]); };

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
          <div><b>When</b> {booked.scheduled_start.slice(0, 10)} {hhmm(booked.scheduled_start)}–{hhmm(booked.scheduled_end)}</div>
          <div><b>Type</b> {booked.modality === "Offline" ? "Home visit" : "Remote (video)"}</div>
          {booked.patrol_car && <div><b>Patrol car</b> {booked.patrol_car.plate_number}</div>}
          <div><b>Where</b> {booked.location.address}</div>
        </div>
        <div className="flex gap-2">
          <Button onClick={reset}>New request</Button>
          {!isPatient && (
            <Button variant="outline" nativeButton={false} render={<Link href={`/graph?type=appointment&id=${booked.appointment_id}`} />}>
              See it in the graph
            </Button>
          )}
        </div>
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
            <div className="rounded-md border bg-neutral-50 px-2 py-1.5">#{DEMO_IDENTITY.patient_id} (you)</div>
          ) : (
            <select className="w-full rounded-md border px-2 py-1.5" value={patientId} onChange={(e) => setPatientId(Number(e.target.value))}>
              {patients.map((p) => <option key={p.patient_id} value={p.patient_id}>#{p.patient_id} {p.full_name}</option>)}
            </select>
          )}
        </label>
        <div className="space-y-1">
          <span className="font-medium">Type of care</span>
          <div className="flex gap-2">
            {(["Offline", "Remote"] as const).map((m) => (
              <Button key={m} size="sm" variant={modality === m ? "default" : "outline"} onClick={() => setModality(m)}>
                {m === "Offline" ? "🚑 Home visit" : "📹 Remote (video)"}
              </Button>
            ))}
          </div>
        </div>
        <label className="space-y-1">
          <span className="font-medium">Date</span>
          <input type="date" className="w-full rounded-md border px-2 py-1.5" value={date} onChange={(e) => setDate(e.target.value)} />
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
          <span className="font-medium">Specialty (optional)</span>
          <select className="w-full rounded-md border px-2 py-1.5" value={specialty} onChange={(e) => setSpecialty(e.target.value)}>
            <option value="">Any</option>
            <option value="GP">General practice</option>
            <option value="CARD">Cardiology</option>
          </select>
        </label>
        <label className="space-y-1">
          <span className="font-medium">Notes (optional)</span>
          <input className="w-full rounded-md border px-2 py-1.5" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. follow-up on cough" />
        </label>
        <div className="col-span-2">
          <Button onClick={search} disabled={loading}>{loading ? "Searching…" : "Find options"}</Button>
          <span className="ml-3 text-xs text-muted-foreground">Urgent? Use the emergency alert instead.</span>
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

          <div className={`grid grid-cols-1 gap-6 ${isPatient ? "" : "xl:grid-cols-[1fr_440px]"}`}>
            <table className="w-full text-sm">
              <thead className="border-b text-left text-muted-foreground">
                <tr><th className="py-2">#</th><th>Match</th><th>Doctor</th><th>Time</th>{modality === "Offline" && <th>Patrol car</th>}<th /></tr>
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
                      {modality === "Offline" && (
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

            {/* Staff only: patients just need the list, not the database picture. */}
            {!isPatient && (
            <div className="space-y-2">
              <div className="text-sm font-medium">How the options connect <span className="font-normal text-muted-foreground">(hover a row)</span></div>
              <GraphView nodes={graph.nodes} links={graph.links} height={380} />
              <GraphLegend labels={["Patient", "Doctor", "TimeSlot", ...(modality === "Offline" ? ["PatrolCar"] : [])]} />
            </div>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
