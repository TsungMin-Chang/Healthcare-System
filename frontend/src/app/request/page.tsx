"use client";
// Request care → see every feasible option → book one.
// PAT-002 (request), GFR-007..GFR-010 (graph search for options + alternatives), GFR-011 (booking, re-checked in PostgreSQL).
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { GraphLegend, GraphView, type GLink, type GNode } from "@/components/graph";
import { ShowGraph } from "@/components/graph/show-graph";
import { useAuth } from "@/components/layout/role-provider";
import { StatusBadge } from "@/components/status-badge";
import { BookingOptionsList } from "@/components/booking-options";
import { apptStatus } from "@/components/appointment-card";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import type { AppointmentRead, BookingOption, BookingOptionList, CareRequestRead, PatientRead } from "@/lib/types";
import { BOOKING_HORIZON_END, DEMO_DATE, TODAY, addDays, ymd } from "@/mocks/data";
import { CARE_TYPES, HOME_VISIT, HOSPITAL_ADDRESS, careLabel, isHomeVisit, isRemote } from "@/lib/modality";
import type { Modality } from "@/lib/types";
import { CLINIC_DAY, HALF_DAYS, type HalfDay, fmtDate, fmtTime } from "@/lib/time";

const hhmm = (iso: string) => fmtTime(iso);
// Time window rules: Hospital and Home visit pick a half-day (Morning 08:30–13:30, Afternoon 13:30–17:00)
// and may narrow it inside that half-day; Remote picks any time 08:30–17:00. Half-hour steps, at least
// 30 minutes, and never in the past. Times come from drop-downs, so only legal times can be chosen.
const toMin = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));
const hm = (m: number) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
const halfHours = (a: string, b: string) => { const out: string[] = []; for (let m = toMin(a); m <= toMin(b); m += 30) out.push(hm(m)); return out; };
/** Earliest start on `date`: the range's start, or the next half hour from now when the date is today. */
const earliestOn = (date: string, start: string) => {
  if (date !== TODAY) return start;
  const now = toMin(fmtTime(new Date().toISOString()));
  return hm(Math.max(toMin(start), Math.ceil(now / 30) * 30));
};
/** First day with a bookable time left: today until the day's last start time (16:30), otherwise tomorrow. */
const firstBookableDay = () => {
  const lastStart = hm(toMin(CLINIC_DAY.to) - 30);
  return fmtTime(new Date().toISOString()) <= lastStart ? TODAY : ymd(addDays(new Date(`${TODAY}T12:00:00`), 1));
};
// The General department (GEN) is the general check-up / "not sure" department (outpatient).
const GENERAL = "GEN";

type Booked = AppointmentRead & { video_link?: string | null }; // video_link is new in the v3 API

export default function RequestPage() {
  const { user } = useAuth();
  const isPatient = user?.role === "patient";
  const myPatientId = user?.patient_id ?? 1;
  // A patient may book video visits only with the "Remote diagnosis" consent (RD-006).
  const [remoteConsent, setRemoteConsent] = useState<boolean | null>(null);
  const [recordingConsent, setRecordingConsent] = useState<boolean | null>(null); // photos/video during the call
  useEffect(() => {
    if (!isPatient) return;
    api.getConsentStatus(myPatientId, "diagnosis").then((c) => setRemoteConsent(c.active)).catch(() => setRemoteConsent(false));
    api.getConsentStatus(myPatientId, "recording").then((c) => setRecordingConsent(c.active)).catch(() => setRecordingConsent(false));
  }, [isPatient, myPatientId]);
  const remoteLocked = isPatient && remoteConsent !== true;

  // ---- step 1: the request form
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [patientId, setPatientId] = useState<number>(1);
  const [modality, setModality] = useState<Modality>(HOME_VISIT);
  const [firstDay] = useState(firstBookableDay);
  const [date, setDate] = useState(() => (DEMO_DATE > firstDay ? DEMO_DATE : firstDay));
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [half, setHalf] = useState<HalfDay | null>(null);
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

  // The allowed range for this type of care, and the legal start / end times in it.
  const range = isRemote(modality) ? CLINIC_DAY : half ? HALF_DAYS[half] : null;
  const fromOptions = range ? halfHours(earliestOn(date, range.from), range.to).slice(0, -1) : [];
  const toOptions = range && from ? halfHours(from, range.to).slice(1) : [];
  /** Fill the whole allowed range (or clear it if nothing is left today). */
  const fill = (r: { from: string; to: string } | null, d: string) => {
    const start = r ? earliestOn(d, r.from) : "";
    if (!r || toMin(start) + 30 > toMin(r.to)) { setFrom(""); setTo(""); return; }
    setFrom(start); setTo(r.to);
  };

  // PAT-002: the window must be inside the next 14 days; the times must be legal for the type of care.
  // Red only for something wrong the user did (a date outside the allowed days, no times left in the
  // chosen half-day). Not picked yet is not an error: Find options just stays grey until it's complete.
  const dateError =
    date < firstDay ? (date < TODAY ? "That date has already passed." : "No times are left today. Choose a later date.") :
    date > BOOKING_HORIZON_END ? `You can book up to 14 days ahead (until ${BOOKING_HORIZON_END}).` : "";
  const timeError = !dateError && range && fromOptions.length === 0
    ? `No ${half ? half.toLowerCase() : ""} times are left today. Choose ${half === "Morning" ? "the afternoon or " : ""}a later date.` : "";
  const dateProblem = dateError || timeError;
  const incomplete = !range || !fromOptions.includes(from) || !toOptions.includes(to);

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

  const book = async (o: BookingOption): Promise<boolean> => {
    if (!request) return false;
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
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        // GFR-011: the graph said free, PostgreSQL said no. Keep the user moving.
        setTaken((t) => [...t, o.option_id]);
        toast.error("Someone just took that slot. Please pick another option.", { description: e.message });
      } else toast.error((e as Error).message);
      return false;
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
          <div><b>Appointment</b> #{booked.appointment_id} · <StatusBadge value={apptStatus(booked.status)} /></div>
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
      <h1 className="text-2xl font-semibold">{isPatient ? "Book a visit" : "Book for a patient"}</h1>

      {/* ---------- step 1: form ---------- */}
      <section className="grid max-w-3xl grid-cols-2 gap-4 rounded-lg border p-4 text-sm">
        {/* Staff choose the patient; a patient always books for themselves, so no field for them. */}
        {!isPatient && (
          <label className="space-y-1">
            <span className="font-medium">Patient</span>
            <select className="w-full rounded-md border px-2 py-1.5" value={patientId} onChange={(e) => setPatientId(Number(e.target.value))}>
              {patients.map((p) => <option key={p.patient_id} value={p.patient_id}>#{p.patient_id} {p.full_name}</option>)}
            </select>
          </label>
        )}
        <div className="space-y-1">
          <span className="font-medium">Type of care</span>
          <div className="flex flex-wrap gap-2">
            {CARE_TYPES.map((t) => (
              <Button key={t.value} size="sm" variant={modality === t.value ? "default" : "outline"}
                disabled={isRemote(t.value) && remoteLocked}
                onClick={() => { setModality(t.value); setHalf(null); fill(isRemote(t.value) ? CLINIC_DAY : null, date); }}>
                {t.icon} {t.label}
              </Button>
            ))}
          </div>
          {isPatient && isRemote(modality) && recordingConsent === false && (
            <div className="space-y-1 rounded-md border border-[var(--warning)] bg-[var(--warning-bg)] p-2 text-xs">
              <div>📹 During a video visit the doctor may need to save photos or short clips. Please also give your <b>Recording</b> consent before the call.</div>
              <Button size="xs" variant="outline" render={<Link href="/patient/records?tab=consents" />} nativeButton={false}>Open My consents</Button>
            </div>
          )}
          {remoteLocked && remoteConsent === false && (
            <p className="text-xs">
              📹 Video visits need your <b>Remote diagnosis</b> consent first.{" "}
              <Link href="/patient/records?tab=consents" className="font-medium text-[var(--brand-primary)] underline">Give it in My consents →</Link>
            </p>
          )}
          <span className="text-xs text-muted-foreground">{CARE_TYPES.find((t) => t.value === modality)?.patientHint}</span>
        </div>
        <label className="space-y-1">
          <span className="font-medium">Date</span>
          <input type="date" min={firstDay} max={BOOKING_HORIZON_END} className={`w-full rounded-md border px-2 py-1.5 ${dateError ? "border-[var(--danger)]" : ""}`} value={date} onChange={(e) => { setDate(e.target.value); fill(range, e.target.value); }} />
          <span className="text-xs text-muted-foreground">You can book up to 14 days ahead.</span>
        </label>
        <div className="space-y-1">
          <span className="font-medium">Time window *</span>
          {!isRemote(modality) && (
            <div className="flex flex-wrap gap-2">
              {(Object.keys(HALF_DAYS) as HalfDay[]).map((h) => (
                <Button key={h} size="sm" variant={half === h ? "default" : "outline"} onClick={() => { setHalf(h); fill(HALF_DAYS[h], date); }}>
                  {h === "Morning" ? "☀️" : "🌇"} {h} {HALF_DAYS[h].from}–{HALF_DAYS[h].to}
                </Button>
              ))}
            </div>
          )}
          <div className="flex items-center gap-2">
            <select className="rounded-md border px-2 py-1.5" value={from} disabled={!range} onChange={(e) => { setFrom(e.target.value); if (to <= e.target.value) setTo(hm(toMin(e.target.value) + 30)); }}>
              <option value="">From…</option>
              {fromOptions.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
            to
            <select className="rounded-md border px-2 py-1.5" value={to} disabled={!range || !from} onChange={(e) => setTo(e.target.value)}>
              <option value="">To…</option>
              {toOptions.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>
          <span className="text-xs text-muted-foreground">
            {isRemote(modality) ? `Video visits: any time ${CLINIC_DAY.from}–${CLINIC_DAY.to}.` : "Choose a half-day, then narrow the times if you like (they stay inside that half-day)."}
          </span>
        </div>
        <label className="space-y-1">
          <span className="font-medium">Department *</span>
          <select className={`w-full rounded-md border px-2 py-1.5 ${specialty ? "" : "text-muted-foreground"}`} value={specialty} onChange={(e) => setSpecialty(e.target.value)}>
            <option value="">Choose a department…</option>
            {specialties.some((sp) => sp.specialty_code === GENERAL) && <option value={GENERAL}>🩺 General check-up / not sure (outpatient)</option>}
            {specialties.filter((sp) => sp.specialty_code !== GENERAL).map((sp) => <option key={sp.specialty_code} value={sp.specialty_code}>{sp.name}</option>)}
          </select>
          <span className="text-xs text-muted-foreground">For a general check-up or if you&apos;re not sure, choose the first one (a general doctor sees you).</span>
        </label>
        <label className="space-y-1">
          <span className="font-medium">Notes (optional)</span>
          <input className="w-full rounded-md border px-2 py-1.5" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. follow-up on cough" />
        </label>
        <div className="col-span-2">
          {dateProblem && <p className="mb-2 text-sm text-[var(--danger)]">{dateProblem}</p>}
          <Button onClick={search} disabled={loading || !!dateProblem || incomplete || !specialty}>{loading ? "Searching…" : "Find options"}</Button>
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
          <h2 className="text-lg font-semibold">Choose a doctor</h2>

          <div className={`grid grid-cols-1 gap-6 ${!isPatient && showGraph ? "xl:grid-cols-[1fr_440px]" : ""}`}>
            <BookingOptionsList
              result={result}
              onBook={book}
              taken={taken}
              busy={booking !== null}
              showCar={isHomeVisit(modality) && !isPatient}
              onHover={(id) => id && setSelected(id)}
            />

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
