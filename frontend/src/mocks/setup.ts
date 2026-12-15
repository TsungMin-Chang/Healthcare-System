// Mock API for the admin setup forms (ADM-002, SD-001), patient details (PAT-001),
// unsigned records (DM-005) and road reports (RT-002). Shapes follow docs/openapi.json.
import { ApiError } from "@/lib/api";
import type {
  CarEquipmentCreate, CarEquipmentRead, CrewAssignmentCreate, CrewAssignmentRead, DoctorAvailabilityCreate, DoctorAvailabilityRead,
  EquipmentRead, Page, PatientLocationCreate, PatientLocationRead, PatientRead, PatientUpdate, PatrolCarCreate, PatrolCarRead,
  PatrolScheduleCreate, PatrolScheduleRead, TrafficEventCreate, TrafficEventRead, UnsignedDiagnosis,
} from "@/lib/types";
import { DEMO_DATE, cars, patients, schedules } from "./data";
import { listCrewAssignments } from "./handlers";
import { logRoadReport } from "./realtime";

const page = <T,>(items: T[]): Page<T> => ({ items, total: items.length, limit: 100, offset: 0 });
const now = () => new Date().toISOString();
const nextId = (xs: number[]) => Math.max(0, ...xs) + 1;
const overlap = (a1: string, a2: string, b1: string, b2: string) => a1 < b2 && b1 < a2;

// ---------- PAT-001: a patient's own details ----------
export function getPatient(id: number): PatientRead {
  const p = patients.find((x) => x.patient_id === id);
  if (!p) throw new ApiError(404, "not_found", `Patient ${id} not found.`);
  return p;
}
export function updatePatient(id: number, body: PatientUpdate): PatientRead {
  const p = getPatient(id);
  for (const [k, v] of Object.entries(body)) if (v !== undefined) (p as Record<string, unknown>)[k] = v === "" ? null : v;
  p.updated_at = now();
  return p;
}
let locId = 950;
export function addPatientLocation(id: number, body: PatientLocationCreate): PatientLocationRead {
  const p = getPatient(id);
  if (!body.location?.geometry && !body.location_id) throw new ApiError(422, "validation_error", "Pick the new home on the map.");
  const location = { location_id: ++locId, address: body.location?.address ?? null, location_type: "home" as const, geometry: body.location!.geometry!, updated_at: now() };
  const row: PatientLocationRead = { patient_location_id: locId, patient_id: id, location, label: body.label ?? "Home", is_primary: body.is_primary ?? true, valid_from: now(), valid_to: null };
  if (row.is_primary) {
    if (p.primary_location) p.primary_location = { ...p.primary_location, is_primary: false, valid_to: now() };
    p.primary_location = row;
  }
  return row;
}

// ---------- ADM-002: doctors' weekly hours (setting + the car they ride in) ----------
const hours: DoctorAvailabilityRead[] = [
  ...[1, 2, 3, 4, 5].flatMap((day, i) => [
    { availability_id: i * 2 + 1, doctor_id: 1, day_of_week: day, start_time: "09:00:00", end_time: "12:00:00", slot_type: "regular" as const, setting: "home_visit" as const, patrol_car_id: 1, updated_at: now() },
    { availability_id: i * 2 + 2, doctor_id: 1, day_of_week: day, start_time: "14:00:00", end_time: "17:00:00", slot_type: "regular" as const, setting: "hospital" as const, patrol_car_id: null, updated_at: now() },
  ]),
  { availability_id: 20, doctor_id: 2, day_of_week: 1, start_time: "09:00:00", end_time: "12:00:00", slot_type: "regular", setting: "hospital", patrol_car_id: null, updated_at: now() },
  { availability_id: 21, doctor_id: 3, day_of_week: 2, start_time: "13:00:00", end_time: "17:00:00", slot_type: "regular", setting: "home_visit", patrol_car_id: 2, updated_at: now() },
];
export const listAvailabilities = (doctor_id: number) => hours.filter((h) => h.doctor_id === doctor_id).sort((a, b) => a.day_of_week - b.day_of_week || a.start_time.localeCompare(b.start_time));
export function addAvailability(doctor_id: number, b: DoctorAvailabilityCreate): DoctorAvailabilityRead {
  const t = (x: string) => (x.length === 5 ? `${x}:00` : x);
  if (t(b.end_time) <= t(b.start_time)) throw new ApiError(422, "validation_error", "The end must be after the start.");
  const setting = b.setting ?? "hospital";
  if (setting === "home_visit" && !b.patrol_car_id) throw new ApiError(422, "car_required", "Home-visit hours need the car the doctor rides in.");
  if (setting === "hospital" && b.patrol_car_id) throw new ApiError(422, "car_not_allowed", "Hospital hours have no car.");
  // v4: a car carries one doctor at a time
  const clash = hours.find((h) => h.patrol_car_id && h.patrol_car_id === b.patrol_car_id && h.doctor_id !== doctor_id && h.day_of_week === b.day_of_week && overlap(h.start_time, h.end_time, t(b.start_time), t(b.end_time)));
  if (clash) throw new ApiError(409, "car_has_doctor", `That car already carries doctor #${clash.doctor_id} at that time.`);
  const row: DoctorAvailabilityRead = { availability_id: nextId(hours.map((h) => h.availability_id)), doctor_id, day_of_week: b.day_of_week, start_time: t(b.start_time), end_time: t(b.end_time), slot_type: b.slot_type ?? "regular", setting, patrol_car_id: b.patrol_car_id ?? null, updated_at: now() };
  hours.push(row);
  return row;
}
export function deleteAvailability(_doctor_id: number, id: number) {
  const i = hours.findIndex((h) => h.availability_id === id);
  if (i < 0) throw new ApiError(404, "not_found", `Availability ${id} not found.`);
  hours.splice(i, 1);
}

// ---------- SD-001: patrol cars and their weekly area schedule ----------
export function createPatrolCar(b: PatrolCarCreate): PatrolCarRead {
  if (cars.some((c) => c.plate_number.toLowerCase() === b.plate_number.trim().toLowerCase())) throw new ApiError(409, "duplicate", `Plate ${b.plate_number} already exists.`);
  const id = nextId(cars.map((c) => c.patrol_car_id));
  cars.push({ patrol_car_id: id, plate_number: b.plate_number.trim(), status: "idle", lon: 120.968, lat: 24.801, active_route_id: null });
  return { patrol_car_id: id, plate_number: b.plate_number.trim(), vehicle_model: b.vehicle_model ?? null, status: "idle", current_position: { type: "Point", coordinates: [120.968, 24.801] }, last_seen_at: now(), depot_location_id: 10, updated_at: now() } as PatrolCarRead;
}
// The demo schedule repeats every weekday (Mon-Fri = 1-5).
const weekly: PatrolScheduleRead[] = schedules.flatMap((s) => [1, 2, 3, 4, 5].map((day) => ({
  patrol_schedule_id: s.patrol_schedule_id * 10 + day, patrol_car_id: s.patrol_car_id, area_id: s.area_id, day_of_week: day,
  start_time: s.start_time, end_time: s.end_time, coverage_type: "routine" as const, updated_at: now(),
})));
export const listPatrolSchedules = (q: { patrol_car_id?: number }) =>
  page(weekly.filter((w) => !q.patrol_car_id || w.patrol_car_id === q.patrol_car_id).sort((a, b) => a.day_of_week - b.day_of_week || a.start_time.localeCompare(b.start_time)));
export function createPatrolSchedule(b: PatrolScheduleCreate): PatrolScheduleRead {
  const t = (x: string) => (x.length === 5 ? `${x}:00` : x);
  if (t(b.end_time) <= t(b.start_time)) throw new ApiError(422, "validation_error", "The end must be after the start.");
  const clash = weekly.find((w) => w.patrol_car_id === b.patrol_car_id && w.day_of_week === b.day_of_week && overlap(w.start_time, w.end_time, t(b.start_time), t(b.end_time)));
  if (clash) throw new ApiError(409, "schedule_overlap", "This car is already scheduled in another area at that time.");
  const row: PatrolScheduleRead = { patrol_schedule_id: nextId(weekly.map((w) => w.patrol_schedule_id)), patrol_car_id: b.patrol_car_id, area_id: b.area_id, day_of_week: b.day_of_week, start_time: t(b.start_time), end_time: t(b.end_time), coverage_type: b.coverage_type ?? "routine", updated_at: now() };
  weekly.push(row);
  return row;
}
export function deletePatrolSchedule(id: number) {
  const i = weekly.findIndex((w) => w.patrol_schedule_id === id);
  if (i < 0) throw new ApiError(404, "not_found", `Schedule ${id} not found.`);
  weekly.splice(i, 1);
}

// ---------- ADM-002: equipment on a car ----------
const catalogue: EquipmentRead[] = [
  { equipment_id: 1, name: "AED defibrillator", equipment_type: "AED", description: null, updated_at: now() },
  { equipment_id: 2, name: "Oxygen cylinder", equipment_type: "oxygen", description: null, updated_at: now() },
  { equipment_id: 3, name: "Portable ECG", equipment_type: "ECG", description: "Needed for cardiology home visits", updated_at: now() },
  { equipment_id: 4, name: "Wound care kit", equipment_type: "wound_kit", description: null, updated_at: now() },
];
const onCar: CarEquipmentRead[] = [
  { car_equipment_id: 1, patrol_car_id: 1, equipment: catalogue[0], quantity: 1, expiration_date: null, status: "ok", updated_at: now() },
  { car_equipment_id: 2, patrol_car_id: 1, equipment: catalogue[1], quantity: 2, expiration_date: "2027-06-30", status: "ok", updated_at: now() },
  { car_equipment_id: 3, patrol_car_id: 2, equipment: catalogue[2], quantity: 1, expiration_date: null, status: "ok", updated_at: now() },
  { car_equipment_id: 4, patrol_car_id: 3, equipment: catalogue[3], quantity: 3, expiration_date: "2026-12-01", status: "expired", updated_at: now() },
];
export const listEquipment = () => page(catalogue);
export const listCarEquipment = (car: number) => onCar.filter((e) => e.patrol_car_id === car);
export function addCarEquipment(car: number, b: CarEquipmentCreate): CarEquipmentRead {
  if (onCar.some((e) => e.patrol_car_id === car && e.equipment.equipment_id === b.equipment_id)) throw new ApiError(409, "duplicate", "This car already has that equipment; change its quantity instead.");
  if (b.quantity < 1) throw new ApiError(422, "validation_error", "Quantity must be at least 1.");
  const row: CarEquipmentRead = { car_equipment_id: nextId(onCar.map((e) => e.car_equipment_id)), patrol_car_id: car, equipment: catalogue.find((c) => c.equipment_id === b.equipment_id)!, quantity: b.quantity, expiration_date: b.expiration_date ?? null, status: b.status ?? "ok", updated_at: now() };
  onCar.push(row);
  return row;
}
export function removeCarEquipment(_car: number, id: number) {
  const i = onCar.findIndex((e) => e.car_equipment_id === id);
  if (i < 0) throw new ApiError(404, "not_found", `Equipment row ${id} not found.`);
  onCar.splice(i, 1);
}

// ---------- ADM-002: crew shifts ----------
const shifts: CrewAssignmentRead[] = listCrewAssignments().items;
export const listShifts = (date: string) => page(shifts.filter((s) => s.shift_start.slice(0, 10) === date));
export function createShift(b: CrewAssignmentCreate): CrewAssignmentRead {
  if (b.ends_at <= b.starts_at) throw new ApiError(422, "validation_error", "The end must be after the start.");
  if (shifts.some((s) => s.crew_member_id === b.crew_member_id && overlap(s.shift_start, s.shift_end, b.starts_at, b.ends_at)))
    throw new ApiError(409, "shift_overlap", "This crew member already has a shift at that time.");
  const row: CrewAssignmentRead = { assignment_id: nextId(shifts.map((s) => s.assignment_id)), patrol_car_id: b.patrol_car_id, crew_member_id: b.crew_member_id, shift_start: b.starts_at, shift_end: b.ends_at, updated_at: now() };
  shifts.push(row);
  return row;
}
export function deleteShift(id: number) {
  const i = shifts.findIndex((s) => s.assignment_id === id);
  if (i < 0) throw new ApiError(404, "not_found", `Shift ${id} not found.`);
  shifts.splice(i, 1);
}

// ---------- DM-005: records not signed yet ----------
export function listUnsigned(q: { overdue_only?: boolean; doctor_id?: number }): UnsignedDiagnosis[] {
  const ago = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();
  return [
    { diagnosis_id: 6, doctor_id: 1, patient_id: 2, created_at: ago(30), hours_unsigned: 30, overdue: true, signature_type: null },
    { diagnosis_id: 9, doctor_id: 1, patient_id: 6, created_at: ago(3), hours_unsigned: 3, overdue: false, signature_type: null },
    { diagnosis_id: 12, doctor_id: 3, patient_id: 5, created_at: ago(51), hours_unsigned: 51, overdue: true, signature_type: "institutional" },
  ].filter((r) => (!q.overdue_only || r.overdue) && (!q.doctor_id || r.doctor_id === q.doctor_id)) as UnsignedDiagnosis[];
}

// ---------- RT-002: a road reported blocked or slow ----------
export function reportTrafficEvent(b: TrafficEventCreate): TrafficEventRead {
  const row: TrafficEventRead = {
    traffic_event_id: Math.floor(Date.now() / 1000) % 100000, event_type: b.event_type, severity: b.severity ?? null, is_blocked: b.is_blocked ?? false,
    cost_factor: b.cost_factor ?? 1.5, geometry: b.geometry, starts_at: now(), ends_at: b.ends_at ?? null, source: "manual", external_id: null,
    reported_by: null, is_active: true, updated_at: now(),
  } as TrafficEventRead;
  logRoadReport(row);
  return row;
}
export { DEMO_DATE };
