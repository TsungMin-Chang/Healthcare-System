// Mock Real-Time API: emergencies, dispatch, doctor for an emergency, unavailability, reassignment,
// notifications and the plan change log (RT-005..RT-013, GFR-013, SY-001). Shapes follow docs/openapi.json.
//
// Demo clock: DEMO_NOW = demo day 09:40. Car HC-1201 (Dr. Wang rides in it) has finished stop 1
// and is driving to stop 2. Alert #301 (critical, North Dist.) has just come in by phone.
// Logic mirrors the backend's realtime_service.py / urgent_doctor_service.py, simplified.
import { ApiError } from "@/lib/api";
import { HOME_VISIT, isHomeVisit } from "@/lib/modality";
import { readSession } from "@/lib/session";
import type {
  AppointmentBrief, AppointmentRead, BookingOption, BookingOptionList, CrewDispatchRead, DelayedAppointment, DispatchRead,
  DispatchUpdateRead, DoctorAssignmentCreate, DoctorAssignmentRead, EmergencyAlertCreate, EmergencyAlertRead, LocationRead,
  NotificationRead, NotificationUpdate, Page, PlanChangeRead, ReassignmentProposal, ReassignmentRead, ResourceType,
  ResourceUnavailabilityCreate, ResourceUnavailabilityCreated, ResourceUnavailabilityRead, RouteRead, SlotRead,
  UrgencyLevel, UrgentDoctorCandidateList, AlertStatus,
} from "@/lib/types";
import { DEMO_DATE, roadReports, areas, carBrief, cars, doctorBrief, locById, patients, routes, schedules } from "./data";
import { listAppointments, listCrewAssignments } from "./handlers";

const page = <T,>(items: T[]): Page<T> => ({ items, total: items.length, limit: 100, offset: 0 });
const at = (hhmm: string, day = DEMO_DATE) => `${day}T${hhmm}:00+08:00`;
export const DEMO_NOW = at("09:40");
const ms = (iso: string) => new Date(iso).getTime();
/** An ISO time in Taipei (+08:00), the way the backend returns times. */
const tpe = (t: number) => new Date(t + 8 * 3_600_000).toISOString().slice(0, 19) + "+08:00";
const addMin = (iso: string, m: number) => tpe(ms(iso) + m * 60_000);
const stamp = () => tpe(Date.now());
const hhmm = (iso: string) => tpe(ms(iso)).slice(11, 16);
const ETA_NOTIFY_MINUTES = 15; // RT-011 threshold

// ---------- who is signed in ----------
const me = () => readSession();
const userId = () => {
  const s = me();
  if (!s) return 1;
  if (s.role === "patient") return 100 + (s.patient_id ?? 0);
  if (s.role === "doctor") return 200 + (s.doctor_id ?? 0);
  if (s.role === "crew") return 300 + (s.crew_member_id ?? 0);
  return s.role === "custodian" ? 2 : 1;
};
/** Mailbox key of the signed-in user: p<patient>, d<doctor>, c<crew>, or the username. */
const myBox = () => {
  const s = me();
  if (!s) return "admin";
  if (s.role === "patient") return `p${s.patient_id}`;
  if (s.role === "doctor") return `d${s.doctor_id}`;
  if (s.role === "crew") return `c${s.crew_member_id}`;
  return s.username;
};
const crewOfCar = (car: number) => listCrewAssignments().items.filter((a) => a.patrol_car_id === car).map((a) => a.crew_member_id);
const patientName = (id: number) => patients.find((p) => p.patient_id === id)?.full_name ?? `Patient #${id}`;

// ---------- places and driving ----------
const extraLocs: LocationRead[] = [];
const findLoc = (id: number) => extraLocs.find((l) => l.location_id === id) ?? locById(id);
const lonlat = (l: LocationRead) => l.geometry.coordinates as [number, number];
/** Road distance ≈ 1.35 × straight line, ~25 km/h in town (same rule as the travel-estimate mock). */
function road(from: [number, number], to: [number, number]) {
  const km = Math.hypot((to[0] - from[0]) * 101, (to[1] - from[1]) * 111) * 1.35;
  return { km: Math.round(km * 10) / 10, min: Math.max(2, Math.round(km * 2.4)) };
}
const carPos = (id: number): [number, number] => { const c = cars.find((x) => x.patrol_car_id === id)!; return [c.lon, c.lat]; };
const areaOf = ([lon, lat]: [number, number]) => areas.find((a) => {
  const ring = a.geometry.coordinates[0][0] as number[][];
  const xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]);
  return lon >= Math.min(...xs) && lon <= Math.max(...xs) && lat >= Math.min(...ys) && lat <= Math.max(...ys);
});

// ---------- SY-001: plan change log ----------
const changes: PlanChangeRead[] = [
  { change_id: 2, trigger_type: "traffic", trigger_ref: "traffic_event:7", old_plan: { route_id: 1, stop_2_eta: "10:00" },
    new_plan: { route_id: 1, stop_2_eta: "10:06", note: "Slow traffic on Guangfu Rd. Sec. 2" }, approved_by: null, changed_at: at("07:52") },
  { change_id: 1, trigger_type: "car_unavailable", trigger_ref: "resource_unavailability:1", old_plan: { patrol_car: "HC-1204", status: "idle" },
    new_plan: { patrol_car: "HC-1204", status: "unavailable", reason: "Breakdown: brake warning light" }, approved_by: 1, changed_at: at("07:05") },
];
function logChange(trigger_type: PlanChangeRead["trigger_type"], trigger_ref: string, old_plan: Record<string, unknown> | null, new_plan: Record<string, unknown>) {
  const change_id = Math.max(...changes.map((c) => c.change_id)) + 1;
  changes.unshift({ change_id, trigger_type, trigger_ref, old_plan, new_plan, approved_by: userId(), changed_at: stamp() });
  return change_id;
}
export const listPlanChanges = (q: { trigger_type?: PlanChangeRead["trigger_type"]; changed_from?: string; changed_before?: string } = {}) =>
  page(changes.filter((c) => (!q.trigger_type || c.trigger_type === q.trigger_type)
    && (!q.changed_from || ms(c.changed_at) >= ms(q.changed_from)) && (!q.changed_before || ms(c.changed_at) < ms(q.changed_before))));

/** RT-002: a reported road shows on the maps; the backend then re-plans routes on that road (RT-003). */
export function logRoadReport(e: { traffic_event_id: number; event_type: string; is_blocked: boolean; ends_at?: string | null; geometry: unknown }) {
  const [lon, lat] = (e.geometry as { coordinates: number[] }).coordinates;
  roadReports.push({ id: e.traffic_event_id, coords: [[lon - 0.002, lat - 0.0008], [lon + 0.002, lat + 0.0008]], blocked: e.is_blocked, type: e.event_type, ends_at: e.ends_at ?? null });
  logChange("traffic", `traffic_event:${e.traffic_event_id}`, null, { event_type: e.event_type, blocked: e.is_blocked, at: [lon, lat], note: "Routes on this road are re-planned" });
}

// ---------- RT-011, RT-012: notifications ----------
type Note = NotificationRead & { to: string };
const notes: Note[] = [
  { notification_id: 1, to: "p1", kind: "other", appointment_id: 110, created_at: tpe(Date.now() - 3_600_000), read_at: null, response: null,
    payload: { message: `Reminder: your video call with Dr. Wang Chia-hao is on ${DEMO_DATE} at 15:30.` } },
];
function notify(to: string, kind: NotificationRead["kind"], payload: Record<string, unknown>, appointment_id: number | null) {
  const notification_id = Math.max(0, ...notes.map((n) => n.notification_id)) + 1;
  notes.unshift({ notification_id, to, kind, appointment_id, payload, created_at: stamp(), read_at: null, response: null });
  return 1;
}
export const listNotifications = (unread_only = false) =>
  page(notes.filter((n) => n.to === myBox() && (!unread_only || !n.read_at)).map(strip));

export function updateNotification(id: number, body: NotificationUpdate): NotificationRead {
  const n = notes.find((x) => x.notification_id === id && x.to === myBox());
  if (!n) throw new ApiError(404, "not_found", `Notification ${id} not found.`);
  const answer = body.response ?? (body.selected_option_id ? "accepted" : null);
  if (!answer) {
    if (body.read != null) n.read_at = body.read ? (n.read_at ?? stamp()) : null;
    return strip(n);
  }
  if (n.response) throw new ApiError(409, "already_answered", `Notification ${id} was already answered (${n.response}).`);
  const p = n.payload as Record<string, unknown>;
  if (!["doctor_unavailable", "reassignment"].includes(n.kind) || !p.needs_choice || n.appointment_id == null)
    throw new ApiError(409, "nothing_to_answer", "This notification does not ask for a choice.");
  const result: Record<string, unknown> = { answered_by: userId() };
  if (answer === "cancelled") {
    apptStatus.set(n.appointment_id, "cancelled");
    result.appointment_id = n.appointment_id;
  } else if (answer === "accepted") {
    let option: Record<string, unknown> | null;
    if (body.selected_option_id) {
      const o = getAppointmentAlternatives(n.appointment_id).options.find((x) => x.option_id === body.selected_option_id);
      if (!o) throw new ApiError(409, "option_not_available", `Option ${body.selected_option_id} is not among the current alternatives.`);
      option = optionPayload(o);
    } else if (p.already_moved) option = null; // the system already moved it (GFR-013): accepting keeps it
    else if (!p.proposed_option) throw new ApiError(409, "no_proposal", "There is no proposed time; choose an option from the alternatives.");
    else option = p.proposed_option as Record<string, unknown>;
    if (option) {
      apptStatus.set(n.appointment_id, "rescheduled");
      Object.assign(result, { new_appointment_id: n.appointment_id + 2000, chosen_option: option });
    } else result.appointment_id = n.appointment_id;
  }
  n.response = answer;
  n.read_at ??= stamp();
  n.payload = { ...p, ...result };
  return strip(n);
}
// eslint-disable-next-line @typescript-eslint/no-unused-vars -- drop the mock-only mailbox key
const strip = ({ to, ...n }: Note): NotificationRead => n;

// ---------- appointments the real-time flows touch ----------
const apptStatus = new Map<number, AppointmentBrief["status"]>(); // after a cancel / reschedule
const apptCar = new Map<number, number>(); // after a reassignment (RT-010)
const brief = (a: AppointmentRead): AppointmentBrief => ({
  appointment_id: a.appointment_id, patient_id: a.patient_id, doctor_id: a.doctor.doctor_id,
  patrol_car_id: apptCar.get(a.appointment_id) ?? a.patrol_car?.patrol_car_id ?? null, location_id: a.location.location_id,
  modality: a.modality, scheduled_start: a.scheduled_start, scheduled_end: a.scheduled_end, status: apptStatus.get(a.appointment_id) ?? a.status,
});
/** Dr. Wang's (doctor 1) visits on the demo day; the other demo doctors have none (except Dr. Hsu's 10:00, see below). */
function demoVisits(): AppointmentBrief[] {
  const car = listAppointments({ date: DEMO_DATE, patrol_car_id: 1 }).items;
  const rest = listAppointments({ date: DEMO_DATE }).items.filter((a) => !car.some((c) => c.appointment_id === a.appointment_id));
  return [...car, ...rest].map(brief).concat(hsuVisit());
}
const hsuVisit = (): AppointmentBrief => ({
  appointment_id: 115, patient_id: 5, doctor_id: 2, patrol_car_id: null, location_id: 5, modality: "Hospital",
  scheduled_start: at("10:00"), scheduled_end: at("10:30"), status: apptStatus.get(115) ?? "confirmed",
});
const findVisit = (id: number) => demoVisits().find((v) => v.appointment_id === id);
const overlaps = (v: AppointmentBrief, from: string, to: string) => ms(v.scheduled_start) < ms(to) && ms(from) < ms(v.scheduled_end);

// ---------- RT-005: emergency alerts ----------
const alerts: EmergencyAlertRead[] = [
  { alert_id: 301, patient_id: 4, location: locById(4), urgency_level: 1, description: "Chest pain and shortness of breath for 20 minutes.",
    raised_by: 1, reported_at: at("09:32"), status: "open", source: "phone", caller_name: "Chang Li-ling", caller_relationship: "family",
    appointment_id: null, assigned_doctor_id: null, doctor_assigned_at: null, updated_at: at("09:32") },
  { alert_id: 300, patient_id: 5, location: locById(5), urgency_level: 3, description: "Fell at home this morning, no head injury, would like a check.",
    raised_by: 1, reported_at: at("08:05"), status: "resolved", source: "phone", caller_name: "Li Shu-fen", caller_relationship: "self",
    appointment_id: 120, assigned_doctor_id: 3, doctor_assigned_at: at("08:12"), updated_at: at("09:10") },
];
const getAlert = (id: number) => {
  const a = alerts.find((x) => x.alert_id === id);
  if (!a) throw new ApiError(404, "not_found", `Alert ${id} not found.`);
  return a;
};
const STATUS_ORDER: Record<AlertStatus, number> = { open: 0, dispatched: 1, resolved: 2, cancelled: 3 };

export function listAlerts(q: { status?: AlertStatus; urgency_level?: UrgencyLevel }) {
  const s = me();
  return page(alerts
    .filter((a) => (!q.status || a.status === q.status) && (!q.urgency_level || a.urgency_level === q.urgency_level))
    .filter((a) => s?.role !== "doctor" || a.raised_by === userId()) // a doctor sees the alerts they raised
    .sort((a, b) => STATUS_ORDER[a.status] - STATUS_ORDER[b.status] || a.urgency_level - b.urgency_level || ms(b.reported_at) - ms(a.reported_at)));
}

export function createAlert(body: EmergencyAlertCreate): EmergencyAlertRead {
  const p = patients.find((x) => x.patient_id === body.patient_id);
  if (!p) throw new ApiError(404, "not_found", `Patient ${body.patient_id} not found.`);
  if (!body.description?.trim()) throw new ApiError(422, "validation_error", "Describe what is happening.");
  let location: LocationRead;
  if (body.location_id) location = findLoc(body.location_id);
  else if (body.location?.geometry) {
    location = { location_id: 900 + extraLocs.length, address: body.location.address || "Point picked on the map", location_type: "emergency", geometry: body.location.geometry, updated_at: stamp() };
    extraLocs.push(location);
  } else location = p.primary_location!.location;
  const a: EmergencyAlertRead = {
    alert_id: Math.max(...alerts.map((x) => x.alert_id)) + 1, patient_id: p.patient_id, location, urgency_level: body.urgency_level,
    description: body.description.trim(), raised_by: userId(), reported_at: stamp(), status: "open",
    source: body.source ?? (me()?.role === "doctor" ? "doctor" : "phone"),
    caller_name: body.caller_name ?? null, caller_relationship: body.caller_relationship ?? null,
    appointment_id: null, assigned_doctor_id: null, doctor_assigned_at: null, updated_at: stamp(),
  };
  alerts.push(a);
  return a;
}

export function updateAlert(id: number, body: { status?: "resolved" | "cancelled"; urgency_level?: UrgencyLevel }) {
  const a = getAlert(id);
  if (a.status === "resolved" || a.status === "cancelled") throw new ApiError(409, "alert_closed", `Alert ${id} is already ${a.status}.`);
  if (body.urgency_level) a.urgency_level = body.urgency_level;
  if (body.status) {
    a.status = body.status;
    const d = dispatches.find((x) => x.alert_id === id && ["confirmed", "acknowledged"].includes(x.status));
    if (d) d.status = "completed";
  }
  a.updated_at = stamp();
  return a;
}

// ---------- RT-006, RT-007: dispatch ----------
const dispatches: DispatchRead[] = [];
/** A car carries a doctor when it is out on home visits with a route today (Dr. Wang in HC-1201). */
const carriesDoctor = (car: number) => cars.find((c) => c.patrol_car_id === car)?.active_route_id != null;

export function proposeDispatches(alert_id: number, max = 3): DispatchRead[] {
  const a = getAlert(alert_id);
  if (a.status !== "open") throw new ApiError(409, "alert_not_open", `Alert ${alert_id} is already ${a.status}.`);
  for (let i = dispatches.length - 1; i >= 0; i--) if (dispatches[i].alert_id === alert_id && dispatches[i].status === "proposed") dispatches.splice(i, 1);
  const to = lonlat(a.location);
  const ranked = cars
    .filter((c) => c.status === "idle" || c.status === "en_route") // available: not on a visit, not unavailable
    .filter((c) => !windows.some((w) => w.resource_type === "patrol_car" && w.resource_id === c.patrol_car_id && ms(w.starts_at) <= ms(DEMO_NOW) && ms(DEMO_NOW) < ms(w.ends_at)))
    .map((c) => ({ c, ...road([c.lon, c.lat], to), doctor: carriesDoctor(c.patrol_car_id) }))
    .sort((x, y) => Number(y.doctor) - Number(x.doctor) || x.min - y.min) // RT-006: prefer cars that already carry a doctor
    .slice(0, max);
  let next = Math.max(400, ...dispatches.map((d) => d.dispatch_id)) + 1;
  const made = ranked.map((r, i): DispatchRead => ({
    dispatch_id: next++, alert_id, patrol_car: carBrief(r.c.patrol_car_id), proposal_rank: i + 1, est_minutes: r.min,
    doctor_id: r.doctor ? 1 : null, // Dr. Wang rides in HC-1201
    status: "proposed", proposed_at: stamp(), confirmed_by: null, confirmed_at: null, acknowledged_at: null,
  }));
  dispatches.push(...made);
  return made;
}
export const listDispatches = (alert_id: number) => dispatches.filter((d) => d.alert_id === alert_id);

export function updateDispatch(id: number, status: "confirmed" | "rejected" | "acknowledged" | "completed"): DispatchUpdateRead {
  const d = dispatches.find((x) => x.dispatch_id === id);
  if (!d) throw new ApiError(404, "not_found", `Dispatch ${id} not found.`);
  if (status === "rejected") { d.status = "rejected"; return { dispatch: d, route: null, delayed_appointments: [], plan_change_id: null }; }
  if (status === "acknowledged" || status === "completed") {
    if (status === "acknowledged") d.acknowledged_at = stamp();
    d.status = status;
    return { dispatch: d, route: null, delayed_appointments: [], plan_change_id: null };
  }
  if (d.status !== "proposed") throw new ApiError(409, "dispatch_not_proposed", `Dispatch ${id} is already ${d.status}.`);
  const a = getAlert(d.alert_id);
  d.status = "confirmed"; d.confirmed_by = userId(); d.confirmed_at = stamp();
  for (const o of dispatches) if (o.alert_id === d.alert_id && o.status === "proposed") o.status = "rejected";
  a.status = "dispatched"; a.updated_at = stamp();
  const car = cars.find((c) => c.patrol_car_id === d.patrol_car.patrol_car_id)!;
  car.status = "en_route";
  d.patrol_car = carBrief(car.patrol_car_id);
  const { route, delayed } = insertEmergency(car.patrol_car_id, a, d.est_minutes);
  // RT-011: tell patients whose arrival moved by 15 minutes or more
  for (const x of delayed.filter((x) => x.exceeds_threshold))
    notify(`p${x.appointment.patient_id}`, "eta_change", { appointment_id: x.appointment.appointment_id, route_id: route.route_id, old_eta: x.previous_eta, new_eta: x.new_eta, message: "The patrol car's planned arrival time changed." }, x.appointment.appointment_id);
  const plan_change_id = logChange("alert", `emergency_alert:${a.alert_id}`,
    { route_id: route.supersedes_route_id, patrol_car: car.plate_number },
    { route_id: route.route_id, version: route.version, emergency_stop_eta: hhmm(route.stops.find((s) => s.alert_id)!.eta!), delayed_visits: delayed.map((x) => x.appointment.appointment_id) });
  return { dispatch: d, route, delayed_appointments: delayed, plan_change_id };
}

/** RT-007: the alert becomes the next stop; the rest of the block shifts; the afternoon block keeps its booked start. */
function insertEmergency(carId: number, a: EmergencyAlertRead, est: number): { route: RouteRead; delayed: DelayedAppointment[] } {
  const old = routes.find((r) => r.patrol_car_id === carId && r.is_active);
  const start = carPos(carId), scene = lonlat(a.location);
  const arrive = addMin(DEMO_NOW, est), leave = addMin(arrive, 30); // ~30 minutes with the patient
  const nextId = Math.max(...routes.map((r) => r.route_id)) + 1;
  const emergencyStop = (seq: number): RouteRead["stops"][number] => ({
    route_stop_id: nextId * 100 + seq, stop_seq: seq, location_id: a.location.location_id, point: a.location.geometry,
    appointment_id: null, alert_id: a.alert_id, eta: arrive, delay_minutes: 0, arrived_at: null, reachable: true,
  });
  const delayed: DelayedAppointment[] = [];
  let stops: RouteRead["stops"];
  if (!old) {
    stops = [emergencyStop(1)];
  } else {
    const done = old.stops.filter((s) => s.eta && ms(s.eta) < ms(DEMO_NOW)).map((s) => ({ ...s, arrived_at: s.eta }));
    const left = old.stops.filter((s) => !done.some((x) => x.route_stop_id === s.route_stop_id));
    const morning = left.filter((s) => hhmm(s.eta!) < "12:00"), afternoon = left.filter((s) => hhmm(s.eta!) >= "12:00");
    let shift = 0;
    if (morning[0]) {
      const reach = addMin(leave, road(scene, morning[0].point.coordinates as [number, number]).min);
      shift = Math.max(0, Math.round((ms(reach) - ms(morning[0].eta!)) / 60_000));
    }
    const moved = morning.map((s) => {
      const eta = addMin(s.eta!, shift);
      const v = s.appointment_id ? findVisit(s.appointment_id) : undefined;
      if (v && shift > 0) delayed.push({ appointment: v, previous_eta: s.eta, new_eta: eta, delay_minutes: shift, exceeds_threshold: shift >= ETA_NOTIFY_MINUTES });
      return { ...s, eta, delay_minutes: (s.delay_minutes ?? 0) + shift };
    });
    stops = [...done, emergencyStop(0), ...moved, ...afternoon].map((s, i) => ({ ...s, stop_seq: i + 1 }));
    old.is_active = false;
  }
  const pts = stops.map((s) => s.point.coordinates as [number, number]);
  const line = old ? [...(old.geometry!.coordinates as [number, number][]).slice(0, 3), start, ...pts.slice(stops.findIndex((s) => s.alert_id))] : [start, ...pts];
  const km = line.slice(1).reduce((t, p, i) => t + road(line[i], p).km, 0);
  const route: RouteRead = {
    route_id: nextId, patrol_car_id: carId, route_date: DEMO_DATE, version: (old?.version ?? 0) + 1, is_active: true, reason: "emergency",
    supersedes_route_id: old?.route_id ?? null, distance_km: Math.round(km * 10) / 10,
    est_minutes: line.slice(1).reduce((t, p, i) => t + road(line[i], p).min, 0), computed_at: stamp(),
    geometry: { type: "LineString", coordinates: line }, stops, unreachable: [],
  };
  routes.push(route);
  cars.find((c) => c.patrol_car_id === carId)!.active_route_id = route.route_id;
  return { route, delayed };
}

export function getCrewDispatch(id: number): CrewDispatchRead {
  const d = dispatches.find((x) => x.dispatch_id === id);
  if (!d) throw new ApiError(404, "not_found", `Dispatch ${id} not found.`);
  const a = getAlert(d.alert_id);
  return {
    dispatch_id: d.dispatch_id, alert_id: a.alert_id, status: d.status, urgency_level: a.urgency_level, location: a.location,
    contact_phone: patients.find((p) => p.patient_id === a.patient_id)?.phone ?? null,
    route: routes.find((r) => r.patrol_car_id === d.patrol_car.patrol_car_id && r.is_active) ?? null,
  };
}

// ---------- GFR-013: a doctor for the emergency ----------
const confirmedDispatch = (alert_id: number) => dispatches.find((d) => d.alert_id === alert_id && ["confirmed", "acknowledged", "completed"].includes(d.status));

export function listUrgentDoctors(alert_id: number, q: { patrol_car_id?: number; duration_minutes?: number }): UrgentDoctorCandidateList {
  getAlert(alert_id);
  const d = confirmedDispatch(alert_id);
  const carId = q.patrol_car_id ?? d?.patrol_car.patrol_car_id ?? null;
  const starts_at = d ? addMin(DEMO_NOW, d.est_minutes) : addMin(DEMO_NOW, 15);
  const ends_at = addMin(starts_at, q.duration_minutes ?? 60);
  const list = [
    ...(carId && carriesDoctor(carId) ? [{ doctor: doctorBrief(1), rides_in_car: true, free_now: false, bookings_to_move: [] as number[] }] : []),
    { doctor: doctorBrief(3), rides_in_car: false, free_now: true, bookings_to_move: [] as number[] },
    // Dr. Hsu has a hospital patient at 10:00 who would be moved to another time
    { doctor: doctorBrief(2), rides_in_car: false, free_now: false, bookings_to_move: hsuVisit().status === "confirmed" && overlaps(hsuVisit(), starts_at, ends_at) ? [115] : [] },
  ];
  return { alert_id, patrol_car_id: carId, starts_at, ends_at, candidates: list.map((c, i) => ({ rank: i + 1, ...c })), no_match_reason: null };
}

export function assignUrgentDoctor(alert_id: number, body: DoctorAssignmentCreate): DoctorAssignmentRead {
  const a = getAlert(alert_id);
  if (a.assigned_doctor_id) throw new ApiError(409, "doctor_already_assigned", `A doctor is already assigned to alert ${alert_id}.`);
  const list = listUrgentDoctors(alert_id, { patrol_car_id: body.patrol_car_id, duration_minutes: body.duration_minutes });
  const cand = list.candidates.find((c) => c.doctor.doctor_id === body.doctor_id);
  if (!cand) throw new ApiError(409, "doctor_not_available", "This doctor cannot take the emergency now.");
  const d = confirmedDispatch(alert_id);
  const urgent: AppointmentRead = {
    appointment_id: 700 + alert_id, patient_id: a.patient_id, doctor: doctorBrief(body.doctor_id), patrol_car: carBrief(body.patrol_car_id), crew: [],
    location: a.location, slot_id: null, care_request_id: null, modality: HOME_VISIT, scheduled_start: list.starts_at, scheduled_end: list.ends_at,
    video_link: null, triage_level: a.urgency_level, status: "confirmed", updated_at: stamp(),
  };
  a.assigned_doctor_id = body.doctor_id; a.appointment_id = urgent.appointment_id; a.doctor_assigned_at = stamp(); a.updated_at = stamp();
  const stop = routes.find((r) => r.patrol_car_id === body.patrol_car_id && r.is_active)?.stops.find((s) => s.alert_id === alert_id);
  if (stop) stop.appointment_id = urgent.appointment_id;

  let sent = 0;
  const moved = cand.bookings_to_move.map((id) => {
    const v = findVisit(id)!;
    apptStatus.set(id, "rescheduled");
    const replacement = id + 1000, newStart = at("11:30");
    sent += notify(`p${v.patient_id}`, "doctor_unavailable", {
      reason: "urgent_case", moved_from: id, appointment_id: replacement, old_start: v.scheduled_start, new_start: newStart,
      needs_choice: true, already_moved: true,
      message: "Your doctor was called to an emergency. Your visit was moved to the new time; accept it, choose another option, or cancel.",
    }, replacement);
    return { appointment_id: id, replacement_appointment_id: replacement };
  });
  const job = { alert_id, appointment_id: urgent.appointment_id, patrol_car_id: body.patrol_car_id, address: a.location.address, urgency_level: a.urgency_level, starts_at: list.starts_at };
  sent += notify(`d${body.doctor_id}`, "dispatch", { ...job, message: cand.rides_in_car ? "Emergency: your patrol car is going to an urgent home visit." : "Emergency: join the patrol car for an urgent home visit." }, urgent.appointment_id);
  // dispatch_id lets the crew acknowledge (asked the backend team to add it to this payload)
  for (const c of crewOfCar(body.patrol_car_id))
    sent += notify(`c${c}`, "dispatch", { ...job, dispatch_id: d?.dispatch_id ?? null, doctor_id: body.doctor_id, message: "Emergency dispatch." }, urgent.appointment_id);
  logChange("urgent_case", `emergency_alert:${alert_id}`, { doctor_id: body.doctor_id, bookings: cand.bookings_to_move },
    { urgent_appointment_id: urgent.appointment_id, doctor_id: body.doctor_id, patrol_car_id: body.patrol_car_id, moved });
  return { alert_id, doctor: doctorBrief(body.doctor_id), patrol_car_id: body.patrol_car_id, urgent_appointment: urgent, moved_appointment_ids: moved.map((m) => m.appointment_id), moved, notifications_sent: sent };
}

// ---------- RT-008, RT-009: unavailability ----------
const windows: ResourceUnavailabilityRead[] = [
  { unavailability_id: 1, resource_type: "patrol_car", resource_id: 4, starts_at: at("07:00"), ends_at: at("18:00"), reason: "Breakdown: brake warning light", created_by: 1, updated_at: at("07:05") },
];
export function listUnavailabilities(q: { resource_type?: ResourceType; resource_id?: number }) {
  const s = me();
  return page(windows
    .filter((w) => (!q.resource_type || w.resource_type === q.resource_type) && (!q.resource_id || w.resource_id === q.resource_id))
    .filter((w) => s?.role !== "doctor" || (w.resource_type === "doctor" && w.resource_id === s.doctor_id))
    .sort((a, b) => ms(a.starts_at) - ms(b.starts_at)));
}

const optionPayload = (o: BookingOption) => ({ option_id: o.option_id, doctor_id: o.doctor.doctor_id, doctor_name: o.doctor.full_name, slot_id: o.slot.slot_id, starts_at: o.slot.starts_at, ends_at: o.slot.ends_at });

export function markUnavailable(body: ResourceUnavailabilityCreate): ResourceUnavailabilityCreated {
  const s = me();
  if (s?.role === "doctor" && (body.resource_type !== "doctor" || body.resource_id !== s.doctor_id))
    throw new ApiError(403, "forbidden", "A doctor can only mark themselves unavailable.");
  if (!body.reason?.trim()) throw new ApiError(422, "validation_error", "Give a reason.");
  if (ms(body.ends_at) <= ms(body.starts_at)) throw new ApiError(422, "invalid_window", "The end must be after the start.");
  if (ms(body.ends_at) <= ms(DEMO_NOW)) throw new ApiError(422, "window_in_past", "The unavailability window has already ended.");
  const w: ResourceUnavailabilityRead = {
    unavailability_id: Math.max(...windows.map((x) => x.unavailability_id)) + 1, resource_type: body.resource_type, resource_id: body.resource_id,
    starts_at: body.starts_at, ends_at: body.ends_at, reason: body.reason.trim(), created_by: userId(), updated_at: stamp(),
  };
  windows.push(w);
  const mine = (v: AppointmentBrief) => body.resource_type === "doctor" ? v.doctor_id === body.resource_id
    : body.resource_type === "patrol_car" ? v.patrol_car_id === body.resource_id : false;
  const affected = demoVisits().filter((v) => mine(v) && v.status === "confirmed" && overlaps(v, body.starts_at, body.ends_at));
  let notified = 0;
  if (body.resource_type === "doctor") {
    for (const v of affected) { // RT-008 -> RT-012: propose the best alternative, the patient decides
      const best = getAppointmentAlternatives(v.appointment_id).options[0];
      notified += notify(`p${v.patient_id}`, "doctor_unavailable", {
        reason: "doctor_unavailable", unavailability_id: w.unavailability_id, appointment_id: v.appointment_id, scheduled_start: v.scheduled_start,
        needs_choice: true, proposed_option: best ? optionPayload(best) : null,
        message: "Your doctor is unavailable at this time. Accept the proposed time, choose another option, or cancel.",
      }, v.appointment_id);
    }
  } else if (body.resource_type === "patrol_car") {
    const car = cars.find((c) => c.patrol_car_id === body.resource_id)!;
    if (ms(body.starts_at) <= ms(DEMO_NOW) && ms(DEMO_NOW) < ms(body.ends_at)) car.status = "unavailable";
    for (const v of affected) { // RT-010: visits no car can take get alternatives (RT-012)
      if (isHomeVisit(v.modality) && candidatesFor(v).length === 0) {
        const best = getAppointmentAlternatives(v.appointment_id).options.find((o) => o.patrol_car?.patrol_car_id !== body.resource_id);
        notified += notify(`p${v.patient_id}`, "reassignment", {
          reason: "no_patrol_car", unavailability_id: w.unavailability_id, appointment_id: v.appointment_id, scheduled_start: v.scheduled_start,
          needs_choice: true, proposed_option: best ? optionPayload(best) : null,
          message: "No patrol car can take your home visit at this time. Accept the proposed time, choose another option, or cancel.",
        }, v.appointment_id);
      }
    }
  }
  logChange(body.resource_type === "doctor" ? "doctor_unavailable" : "car_unavailable", `resource_unavailability:${w.unavailability_id}`,
    { appointments: affected }, { unavailability_id: w.unavailability_id, resource_type: w.resource_type, resource_id: w.resource_id, starts_at: w.starts_at, ends_at: w.ends_at, patients_notified: notified });
  return { unavailability: w, affected_appointments: affected };
}

export function cancelUnavailability(id: number) {
  const i = windows.findIndex((w) => w.unavailability_id === id);
  if (i < 0) throw new ApiError(404, "not_found", `Unavailability ${id} not found.`);
  const [w] = windows.splice(i, 1);
  if (w.resource_type === "patrol_car" && !windows.some((x) => x.resource_type === "patrol_car" && x.resource_id === w.resource_id && ms(x.starts_at) <= ms(DEMO_NOW) && ms(DEMO_NOW) < ms(x.ends_at))) {
    const car = cars.find((c) => c.patrol_car_id === w.resource_id);
    if (car?.status === "unavailable") car.status = "idle";
  }
}

// ---------- RT-010: move visits to another car ----------
function candidatesFor(v: AppointmentBrief) {
  const spot = lonlat(findLoc(v.location_id));
  const area = areaOf(spot);
  const time = hhmm(v.scheduled_start) + ":00";
  return cars
    .filter((c) => c.patrol_car_id !== v.patrol_car_id && c.status !== "unavailable")
    .filter((c) => !windows.some((w) => w.resource_type === "patrol_car" && w.resource_id === c.patrol_car_id && overlaps(v, w.starts_at, w.ends_at)))
    .filter((c) => schedules.some((s) => s.patrol_car_id === c.patrol_car_id && s.area_id === area?.area_id && s.start_time <= time && time < s.end_time))
    .filter((c) => !demoVisits().some((o) => o.patrol_car_id === c.patrol_car_id && o.appointment_id !== v.appointment_id && overlaps(o, v.scheduled_start, v.scheduled_end)))
    .map((c) => ({ c, ...road([c.lon, c.lat], spot) }))
    .sort((x, y) => x.km - y.km)
    .map((x, i) => ({ rank: i + 1, patrol_car: carBrief(x.c.patrol_car_id), doctor_id: v.doctor_id, added_distance_km: x.km, added_minutes: x.min }));
}

export function listReassignmentProposals(q: { patrol_car_id?: number; route_id?: number }): ReassignmentProposal[] {
  const carId = q.patrol_car_id ?? routes.find((r) => r.route_id === q.route_id)?.patrol_car_id;
  if (!carId) return [];
  const down = cars.find((c) => c.patrol_car_id === carId)?.status === "unavailable";
  return demoVisits()
    .filter((v) => v.patrol_car_id === carId && v.status === "confirmed" && ms(v.scheduled_start) > ms(DEMO_NOW))
    .sort((a, b) => ms(a.scheduled_start) - ms(b.scheduled_start))
    .map((v) => {
      const candidates = candidatesFor(v);
      const area = areaOf(lonlat(findLoc(v.location_id)))?.area_name ?? "this area";
      return {
        appointment: v, from_patrol_car_id: carId, reason: down ? "car_unavailable" : "delay_threshold", candidates, reassignable: candidates.length > 0,
        not_reassignable_reason: candidates.length ? null : `No other patrol car covers ${area} at ${hhmm(v.scheduled_start)}.`,
      };
    });
}

export function reassignVisit(appointment_id: number, to: number): ReassignmentRead {
  const v = findVisit(appointment_id);
  if (!v) throw new ApiError(404, "not_found", `Appointment ${appointment_id} not found.`);
  if (!candidatesFor(v).some((c) => c.patrol_car.patrol_car_id === to)) throw new ApiError(409, "car_not_eligible", `Patrol car ${to} cannot take this visit at that time.`);
  const from = v.patrol_car_id!;
  apptCar.set(appointment_id, to);
  const fromRoute = routes.find((r) => r.patrol_car_id === from && r.is_active);
  if (fromRoute) fromRoute.stops = fromRoute.stops.filter((s) => s.appointment_id !== appointment_id).map((s, i) => ({ ...s, stop_seq: i + 1 }));
  const msg = { appointment_id, from_patrol_car_id: from, to_patrol_car_id: to, scheduled_start: v.scheduled_start };
  let sent = notify(`p${v.patient_id}`, "reassignment", { ...msg, message: "Another patrol car will bring your doctor at the same time." }, appointment_id);
  sent += notify(`d${v.doctor_id}`, "reassignment", { ...msg, message: "You ride in another patrol car for this visit." }, appointment_id);
  for (const c of crewOfCar(to)) sent += notify(`c${c}`, "reassignment", { ...msg, message: "A visit was added to your car." }, appointment_id);
  const plan_change_id = logChange("car_unavailable", `appointment:${appointment_id}`, { patrol_car_id: from, route_id: fromRoute?.route_id ?? null },
    { patrol_car_id: to, patient: patientName(v.patient_id) });
  return {
    appointment: { ...v, patrol_car_id: to }, from_patrol_car_id: from, from_route_id: fromRoute?.route_id ?? null, to_route: null,
    route_note: `${carBrief(to).plate_number}'s route is re-planned with this visit.`, plan_change_id, notifications_sent: sent,
  };
}

// ---------- GFR-010 alternatives for an existing appointment, RT-008 slots ----------
export function getAppointmentAlternatives(appointment_id: number): BookingOptionList {
  const v = findVisit(appointment_id) ?? findVisit(appointment_id - 1000);
  const day = v?.scheduled_start.slice(0, 10) ?? DEMO_DATE;
  const time = v ? hhmm(v.scheduled_start) : "10:00";
  const home = isHomeVisit(v?.modality);
  const nextDay = tpe(ms(at("00:00", day)) + 86_400_000).slice(0, 10);
  // Time windows: alternatives are whole-window slots too.
  const slot = (slot_id: number, doctor_id: number, starts_at: string): SlotRead => {
    const d = starts_at.slice(0, 10), w = starts_at.slice(11, 16) < "13:30" ? "morning" as const : "afternoon" as const;
    const [a, b] = w === "morning" ? ["08:30", "12:00"] : ["13:30", "17:00"];
    return { slot_id, doctor_id, starts_at: `${d}T${a}:00+08:00`, ends_at: `${d}T${b}:00+08:00`, slot_type: "regular", setting: home ? "home_visit" : "hospital", patrol_car_id: home ? 2 : null, is_free: true, time_window: w };
  };
  const keep = v?.doctor_id ?? 1;
  const other = keep === 3 ? 1 : 3;
  const options: BookingOption[] = [
    { option_id: "a", rank: 1, kind: "alternative", alternative_reason: "other_doctor_same_time", doctor: doctorBrief(other), slot: slot(9001, other, at(time, day)), patrol_car: home ? carBrief(2) : null, previous_doctor: false },
    { option_id: "b", rank: 2, kind: "alternative", alternative_reason: "other_time_same_doctor", doctor: doctorBrief(keep), slot: slot(9002, keep, at("16:30", day)), patrol_car: home ? carBrief(2) : null, previous_doctor: true },
    { option_id: "c", rank: 3, kind: "alternative", alternative_reason: "other_time_same_doctor", doctor: doctorBrief(keep), slot: slot(9003, keep, at(time, nextDay)), patrol_car: home ? carBrief(1) : null, previous_doctor: true },
  ];
  return { graph_may_be_stale: false, stale_entities: [], request_id: 0, appointment_id, no_match_reason: null, options };
}

/** Half-hour slots 09:00-12:00 and 14:00-17:00; booked where the doctor has a visit. */
export function listDoctorSlots(doctor_id: number, q: { starts_from: string; starts_before: string }): SlotRead[] {
  const visits = demoVisits().filter((v) => v.doctor_id === doctor_id && v.status === "confirmed");
  const out: SlotRead[] = [];
  const times = ["09:00", "09:30", "10:00", "10:30", "11:00", "11:30", "14:00", "14:30", "15:00", "15:30", "16:00", "16:30"];
  for (let t = ms(at("00:00", q.starts_from.slice(0, 10))), n = 0; t < ms(q.starts_before) && n < 14; t += 86_400_000, n++) {
    const day = tpe(t).slice(0, 10);
    times.forEach((time, i) => {
      const starts_at = at(time, day);
      const b = visits.find((v) => ms(v.scheduled_start) === ms(starts_at));
      const homeVisit = b ? isHomeVisit(b.modality) : doctor_id === 1 && day === DEMO_DATE && time < "12:00" && time !== "09:30";
      out.push({
        slot_id: doctor_id * 100_000 + n * 100 + i, doctor_id, starts_at, ends_at: addMin(starts_at, 30), slot_type: "regular",
        setting: homeVisit ? "home_visit" : "hospital", patrol_car_id: homeVisit ? (b ? (b.patrol_car_id ?? null) : 1) : null, is_free: !b,
      });
    });
  }
  return out;
}
