// Mock implementations of the API, used while the backend returns 501.
// Each function returns exactly what the real endpoint will return.
import { ApiError } from "@/lib/api";
import type {
  AppointmentCreate, AppointmentRead, BookingOptionList, CareRequestCreate, CareRequestRead, CoverageGapReport,
  CoverageResult, DestructionRequestRead, DiagnosisCreate, DiagnosisRead, DiagnosisTimeline, DiagnosisTimelineEntry,
  ExpiringRecord, GraphEntityType, StatusChangeRead, SignatureRead, AccessLogRead, IntegrityCheckRead, Modality, DiagnosisStatus,
  ConsentStatus, ConsentType, ConsentCreate, ConsentRead, EvidenceFileRead, EvidenceFileType, DestructionLogRead, GraphNeighborhood, Page, PatrolCarPositionCollection, RouteSummary,
} from "@/lib/types";
import { DEMO_DATE, areas, carBrief, cars, doctorBrief, locById, patients, routes, schedules } from "./data";

const page = <T,>(items: T[]): Page<T> => ({ items, total: items.length, limit: 100, offset: 0 });
const now = () => new Date().toISOString();

// ---------- Spatial ----------
export const listAreas = () => page(areas);
export const listPatients = () => page(patients);

export const getCarPositions = (): PatrolCarPositionCollection => ({
  type: "FeatureCollection",
  features: cars.map((c) => ({
    type: "Feature",
    id: c.patrol_car_id,
    geometry: { type: "Point", coordinates: [c.lon, c.lat] },
    properties: { patrol_car_id: c.patrol_car_id, plate_number: c.plate_number, status: c.status, last_seen_at: now(), active_route_id: c.active_route_id },
  })),
});

const inArea = (lon: number, lat: number, areaId: number) => {
  const ring = areas.find((a) => a.area_id === areaId)!.geometry.coordinates[0][0] as number[][];
  const xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]);
  return lon >= Math.min(...xs) && lon <= Math.max(...xs) && lat >= Math.min(...ys) && lat <= Math.max(...ys);
};

export function getCoverage(q: { patient_id?: number; location_id?: number; at: string }): CoverageResult {
  const location = q.patient_id
    ? patients.find((p) => p.patient_id === q.patient_id)!.primary_location!.location
    : locById(q.location_id!);
  const [lon, lat] = location.geometry.coordinates as number[];
  const time = q.at.slice(11, 19); // "HH:MM:SS"
  const hit = areas.filter((a) => inArea(lon, lat, a.area_id));
  const carsHere = schedules
    .filter((s) => hit.some((a) => a.area_id === s.area_id) && s.start_time <= time && time < s.end_time)
    .filter((s) => carBrief(s.patrol_car_id).status !== "unavailable")
    .map((s) => ({ patrol_car: carBrief(s.patrol_car_id), area_id: s.area_id, patrol_schedule_id: s.patrol_schedule_id, coverage_type: "routine" as const, start_time: s.start_time, end_time: s.end_time }));
  return {
    at: q.at, point: location.geometry, location_id: location.location_id,
    covered: carsHere.length > 0,
    message: carsHere.length ? null : "No assigned patrol car covers this location at the requested time.",
    areas: hit.map(({ area_id, area_name, area_type, geometry }) => ({ area_id, area_name, area_type, geometry })),
    patrol_cars: carsHere,
  };
}

export function listRoutes(q: { patrol_car_id?: number }): Page<RouteSummary> {
  return page(
    routes
      .filter((r) => !q.patrol_car_id || r.patrol_car_id === q.patrol_car_id)
      .map((r) => ({
        route_id: r.route_id, patrol_car_id: r.patrol_car_id, route_date: r.route_date, version: r.version,
        is_active: r.is_active, reason: r.reason, supersedes_route_id: r.supersedes_route_id,
        distance_km: r.distance_km, est_minutes: r.est_minutes, computed_at: r.computed_at,
      })),
  );
}
export function getRoute(route_id: number) {
  const r = routes.find((x) => x.route_id === route_id);
  if (!r) throw new ApiError(404, "not_found", `Route ${route_id} not found.`);
  return r;
}

export const getCoverageGaps = (date: string): CoverageGapReport => ({
  date, computed_at: now(), fully_covered_area_ids: [1, 3],
  gaps: [{
    area: (({ area_id, area_name, area_type, geometry }) => ({ area_id, area_name, area_type, geometry }))(areas[1]),
    required_from: "08:00:00", required_to: "18:00:00",
    uncovered_periods: [{ starts_at: `${date}T12:00:00+08:00`, ends_at: `${date}T18:00:00+08:00` }],
    affected_appointments: [{ appointment_id: 104, patient_id: 4, doctor_id: 3, patrol_car_id: null, location_id: 4, modality: "Offline", scheduled_start: `${date}T14:00:00+08:00`, scheduled_end: `${date}T14:30:00+08:00`, status: "confirmed" }],
  }],
});

// ---------- Scheduling ----------
let lastRequest: CareRequestRead | null = null;

export function createCareRequest(body: CareRequestCreate): CareRequestRead {
  const p = patients.find((x) => x.patient_id === body.patient_id)!;
  lastRequest = {
    request_id: 501, patient_id: body.patient_id, location_id: body.location_id ?? p.primary_location!.location.location_id,
    modality: body.modality, window_start: body.window_start, window_end: body.window_end,
    specialty_code: body.specialty_code ?? null, preferred_doctor_id: body.preferred_doctor_id ?? null, notes: body.notes ?? null,
    status: "open", submitted_by: 1, submitted_at: now(), updated_at: now(),
  };
  return lastRequest;
}

let lastOptions: BookingOptionList | null = null;

export function getBookingOptions(request_id: number): BookingOptionList {
  lastOptions = buildOptions(request_id);
  return lastOptions;
}

function buildOptions(request_id: number): BookingOptionList {
  const visit = (lastRequest?.modality ?? "Offline") === "Offline";
  const slot = (slot_id: number, doctor_id: number, hhmm: string) => ({
    slot_id, doctor_id, starts_at: `${DEMO_DATE}T${hhmm}:00+08:00`,
    ends_at: `${DEMO_DATE}T${hhmm.slice(0, 2)}:30:00+08:00`, slot_type: "regular" as const, is_free: true,
  });
  return {
    graph_may_be_stale: false, stale_entities: [], request_id, appointment_id: null, no_match_reason: null,
    options: [
      { option_id: "a", rank: 1, kind: "as_requested", alternative_reason: null, doctor: doctorBrief(1), slot: slot(201, 1, "10:00"), patrol_car: visit ? carBrief(1) : null, previous_doctor: true },
      { option_id: "b", rank: 2, kind: "as_requested", alternative_reason: null, doctor: doctorBrief(2), slot: slot(204, 2, "10:00"), patrol_car: visit ? carBrief(2) : null, previous_doctor: true },
      { option_id: "c", rank: 3, kind: "alternative", alternative_reason: "other_time_same_doctor", doctor: doctorBrief(1), slot: slot(203, 1, "14:00"), patrol_car: visit ? carBrief(2) : null, previous_doctor: true },
      { option_id: "d", rank: 4, kind: "alternative", alternative_reason: "other_doctor_same_time", doctor: doctorBrief(3), slot: slot(301, 3, "10:00"), patrol_car: visit ? carBrief(1) : null, previous_doctor: false },
    ],
  };
}

export function bookAppointment(body: AppointmentCreate): AppointmentRead {
  // Slot 204 simulates the race GFR-011 protects against: it looked free in the graph, but PostgreSQL says no.
  if (body.slot_id === 204) throw new ApiError(409, "booking_conflict", "Dr. Hsu Ya-ting already has an appointment between 10:00 and 10:30.");
  const req = lastRequest;
  const slot = lastOptions?.options.find((o) => o.slot.slot_id === body.slot_id)?.slot;
  return {
    appointment_id: 900, patient_id: req?.patient_id ?? 1, doctor: doctorBrief(body.doctor_id),
    patrol_car: body.patrol_car_id ? carBrief(body.patrol_car_id) : null, crew: [],
    location: locById(req?.location_id ?? 1), slot_id: body.slot_id, care_request_id: body.care_request_id,
    modality: req?.modality ?? "Offline", scheduled_start: slot?.starts_at ?? `${DEMO_DATE}T10:00:00+08:00`, scheduled_end: slot?.ends_at ?? `${DEMO_DATE}T10:30:00+08:00`,
    triage_level: null, status: "confirmed", updated_at: now(),
  };
}

export function getNeighborhood(entity_type: GraphEntityType, entity_id: number): GraphNeighborhood {
  const n = (label: string, source_id: number, properties: Record<string, unknown> = {}) => ({ id: `${label}:${source_id}`, label, source_id, properties });
  const e = (type: string, source: string, target: string) => ({ id: `${source}-${type}-${target}`, type, source, target, properties: {} });
  const nodes = [
    n("Patient", 1, { birth_year: 1941 }), n("Location", 1), n("Area", 1, { area_name: "East District (NTHU)" }),
    n("Doctor", 1, { full_name: "Dr. Wang Chia-hao" }), n("Doctor", 2, { full_name: "Dr. Hsu Ya-ting" }),
    n("Appointment", 101, { status: "confirmed" }), n("TimeSlot", 201), n("PatrolCar", 1, { plate_number: "HC-1201" }),
    n("Clinic", 1, { name: "Hsinchu Home-Care Clinic" }), n("CrewMember", 1, { role: "driver" }),
  ];
  const edges = [
    e("LIVES_AT", "Patient:1", "Location:1"), e("IN_AREA", "Location:1", "Area:1"),
    e("FOR", "Appointment:101", "Patient:1"), e("WITH", "Appointment:101", "Doctor:1"),
    e("USES", "Appointment:101", "TimeSlot:201"), e("SERVED_BY", "Appointment:101", "PatrolCar:1"),
    e("TREATED", "Doctor:1", "Patient:1"), e("TREATED", "Doctor:2", "Patient:1"),
    e("PRACTICES_IN", "Doctor:1", "Area:1"), e("PRACTICES_IN", "Doctor:2", "Area:1"),
    e("WORKS_AT", "Doctor:1", "Clinic:1"), e("WORKS_AT", "Doctor:2", "Clinic:1"),
    e("COVERS", "PatrolCar:1", "Area:1"), e("STAFFED_BY", "PatrolCar:1", "CrewMember:1"),
  ];
  // Re-label the sample's centre node with the ID that was asked for, so the picture matches the request.
  const label = { patient: "Patient", appointment: "Appointment", patrol_car: "PatrolCar" }[entity_type];
  const oldId = nodes.find((x) => x.label === label)!.id;
  const newId = `${label}:${entity_id}`;
  const swap = (id: string) => (id === oldId ? newId : id);
  const outNodes = nodes.map((x) => (x.id === oldId ? { ...x, id: newId, source_id: entity_id } : x));
  const outEdges = edges.map((x) => ({ ...x, id: `${swap(x.source)}-${x.type}-${swap(x.target)}`, source: swap(x.source), target: swap(x.target) }));
  const center = outNodes.find((x) => x.id === newId)!;
  return { center, nodes: outNodes, edges: outEdges, depth: 2, truncated: false, graph_may_be_stale: false };
}

// ---------- Remote diagnosis ----------
const user = (user_id: number, username: string, role: "doctor" | "patient" | "admin" | "crew" | "custodian") => ({ user_id, username, role });

function entry(p: Partial<DiagnosisTimelineEntry> & Pick<DiagnosisTimelineEntry, "diagnosis_id" | "diagnosed_at" | "disease_name">): DiagnosisTimelineEntry {
  return {
    patient_id: 1, doctor: doctorBrief(1), appointment_id: null, modality: "Remote", identity_check_method: "NHI card shown on video",
    symptoms: null, icd10_code: null, summary: null, treatment: null, medications: [], status: "current",
    is_signed: true, signature_type: "doctor", signed_at: p.diagnosed_at, is_human_trial: false,
    retention_until: `${Number(p.diagnosed_at.slice(0, 4)) + 7}${p.diagnosed_at.slice(4, 10)}`,
    created_at: p.diagnosed_at, updated_at: p.diagnosed_at, evidence_files: [], ...p,
  };
}

// In-memory changes so signing / status changes survive until the page reloads.
const signed = new Set<number>();
const statusOverride = new Map<number, DiagnosisStatus>();

export function getDiagnosisTimeline(patient_id: number, f: { modality?: Modality; status?: DiagnosisStatus } = {}): DiagnosisTimeline {
  const all = baseTimeline(patient_id).map((d) => ({
    ...d,
    status: statusOverride.get(d.diagnosis_id) ?? d.status,
    ...(signed.has(d.diagnosis_id) ? { is_signed: true, signature_type: "doctor" as const, signed_at: now() } : {}),
  }));
  return {
    patient_id,
    diagnoses: all.filter((d) => (!f.modality || d.modality === f.modality) && (!f.status || d.status === f.status)),
  };
}

function baseTimeline(patient_id: number): DiagnosisTimelineEntry[] {
  return [
      entry({ diagnosis_id: 4, diagnosed_at: "2026-12-03T15:20:00+08:00", disease_name: "Cough", icd10_code: "R05", symptoms: "Dry cough for 5 days, no fever", treatment: "Rest, fluids; follow-up home visit", appointment_id: 98, is_signed: false, signature_type: null, signed_at: null,
        evidence_files: [{
          evidence_id: 32, diagnosis_id: 4, appointment_id: 98, uploaded_by: 21, file_type: "image", mime_type: "image/jpeg",
          size_bytes: 2_300_000, sha256: "1a7d93e0c4b5f6a8d2e3c1b0a9f8e7d6c5b4a3f2e1d0c9b8a7f6e5d4c3b2a1f0",
          captured_at: "2026-12-03T08:40:00+08:00", stored_at: "2026-12-03T08:41:00+08:00",
          integrity_status: "ok", last_verified_at: "2026-12-04T03:00:00+08:00", retention_until: "2033-12-03", deleted: false,
          viewers: [{ user: user(11, "dr.wang", "doctor"), action: "view", accessed_at: "2026-12-03T15:05:00+08:00" }],
        }] }),
      entry({
        diagnosis_id: 3, diagnosed_at: "2026-11-20T10:05:00+08:00", disease_name: "Acute upper respiratory infection", icd10_code: "J06.9",
        symptoms: "Sore throat, mild fever 37.8°C", treatment: "Symptomatic treatment",
        medications: [{ medication_id: 1, drug_name: "Acetaminophen", dose: "500 mg", frequency: "every 6 h as needed", duration_days: 5 }],
        appointment_id: 95, status: "past",
        evidence_files: [{
          evidence_id: 31, diagnosis_id: 3, appointment_id: 95, uploaded_by: 11, file_type: "video", mime_type: "video/mp4",
          size_bytes: 18_400_000, sha256: "9f2c4a1be07d33c8a5e1f6b2d4c9a0e7b3f8d2c1a6e5b4c3d2e1f0a9b8c7d6e5",
          captured_at: "2026-11-20T10:01:00+08:00", stored_at: "2026-11-20T10:06:00+08:00",
          integrity_status: "ok", last_verified_at: "2026-12-04T03:00:00+08:00", retention_until: "2033-11-20", deleted: false,
          viewers: [
            { user: user(11, "dr.wang", "doctor"), action: "view", accessed_at: "2026-11-20T10:30:00+08:00" },
            { user: user(12, "dr.hsu", "doctor"), action: "view", accessed_at: "2026-11-25T14:12:00+08:00" },
            { user: user(21, "lin.meihua", "patient"), action: "download", accessed_at: "2026-11-26T19:40:00+08:00" },
          ],
        }],
      }),
      entry({
        diagnosis_id: 2, diagnosed_at: "2026-09-02T09:30:00+08:00", disease_name: "Essential hypertension", icd10_code: "I10",
        doctor: doctorBrief(2), modality: "Offline", treatment: "Lifestyle advice, daily BP log",
        medications: [{ medication_id: 2, drug_name: "Amlodipine", dose: "5 mg", frequency: "once daily", duration_days: 90 }],
      }),
      entry({
        diagnosis_id: 1, diagnosed_at: "2019-12-20T16:00:00+08:00", disease_name: "Low back pain", icd10_code: "M54.5",
        doctor: doctorBrief(3), status: "past", treatment: "Physiotherapy referral",
      }),
  ].map((d) => ({ ...d, patient_id }));
}

export const listStatusChanges = (diagnosis_id: number): StatusChangeRead[] =>
  diagnosis_id === 3
    ? [{ update_id: 1, diagnosis_id: 3, updated_by: 11, changed_at: "2026-11-27T09:10:00+08:00", previous_status: "current", new_status: "past", notes: "Recovered at follow-up call" }]
    : [];

export function changeDiagnosisStatus(diagnosis_id: number, new_status: DiagnosisStatus, notes?: string): StatusChangeRead {
  const before = statusOverride.get(diagnosis_id) ?? (diagnosis_id === 1 || diagnosis_id === 3 ? "past" : "current");
  statusOverride.set(diagnosis_id, new_status);
  return { update_id: Date.now(), diagnosis_id, updated_by: 11, changed_at: now(), previous_status: before, new_status, notes: notes ?? null };
}

export function signDiagnosis(diagnosis_id: number): SignatureRead {
  signed.add(diagnosis_id);
  return { diagnosis_id, record_hash: "4be1c0ffee", signature_type: "doctor", signed_at: now() };
}

export function listAccessLogs(q: { diagnosis_id?: number; evidence_id?: number }): Page<AccessLogRead> {
  const row = (log_id: number, u: ReturnType<typeof user> | null, action: AccessLogRead["action"], outcome: AccessLogRead["outcome"], accessed_at: string): AccessLogRead => ({
    log_id, user: u, diagnosis_id: q.diagnosis_id ?? null, evidence_id: q.evidence_id ?? null, action, outcome, purpose_code: "clinical_care", accessed_at, ip_address: "10.0.0." + log_id,
  });
  return page([
    row(5, user(11, "dr.wang", "doctor"), "view", "allowed", now()),
    row(4, user(1, "dispatcher.chen", "admin"), "view", "denied", "2026-12-02T11:03:00+08:00"),
    row(3, user(21, "lin.meihua", "patient"), "view", "allowed", "2026-11-26T19:38:00+08:00"),
    row(2, user(12, "dr.hsu", "doctor"), "view", "allowed", "2026-11-25T14:10:00+08:00"),
    row(1, user(11, "dr.wang", "doctor"), "edit", "allowed", "2026-11-20T10:20:00+08:00"),
  ]);
}

export const checkIntegrity = (evidence_id: number): IntegrityCheckRead => ({
  evidence_id, expected_sha256: "9f2c4a1b…d6e5", actual_sha256: "9f2c4a1b…d6e5", integrity_status: "ok", verified_at: now(),
});

export function createDiagnosis(body: DiagnosisCreate): DiagnosisRead {
  if (!body.identity_check_method) throw new ApiError(422, "validation_error", "Identity check method is required (RD-004).");
  return { ...body, diagnosis_id: 5, doctor_id: 1, status: "current", created_at: now() } as unknown as DiagnosisRead;
}

// ---------- Records compliance ----------
// days_left is computed from today's date (Taipei), so the demo stays correct on any day.
const todayTaipei = () => new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Taipei" }));
const daysUntil = (date: string) => Math.round((new Date(`${date}T00:00:00`).getTime() - new Date(todayTaipei().toDateString()).getTime()) / 86_400_000);

type Rec = Omit<ExpiringRecord, "days_left" | "pending_destruction_request_id">;
const records: Rec[] = [
  { record_type: "evidence", record_id: 5, patient_id: 6, file_type: "image", retention_until: "2026-12-02" }, // already expired
  { record_type: "diagnosis", record_id: 1, patient_id: 1, file_type: null, retention_until: "2026-12-20" },
  { record_type: "evidence", record_id: 7, patient_id: 2, file_type: "image", retention_until: "2026-12-28" },
  { record_type: "diagnosis", record_id: 41, patient_id: 4, file_type: null, retention_until: "2027-01-02" },
];
const requests = new Map<number, DestructionRequestRead>([
  [5, { request_id: 5, record_type: "diagnosis", record_id: 41, requested_by: 31, requested_at: "2026-12-01T10:00:00+08:00", status: "pending", decided_by: null, decided_at: null, destruction_id: null }],
]);
const destructionLogs: DestructionLogRead[] = [
  { destruction_id: 1, record_type: "evidence", record_id: 2, file_sha256: "c3ab8ff13720e8ad9047dd39466b3c8974e592c2fa383d4a3960714caef0c4f2", destroyed_at: "2026-11-15T09:30:00+08:00", approved_by: 31, method: "secure_delete" },
];
const pendingFor = (r: Rec) => [...requests.values()].find((q) => q.record_type === r.record_type && q.record_id === r.record_id && q.status === "pending");

export const listExpiringRecords = (within_days = 30, record_type?: "diagnosis" | "evidence"): ExpiringRecord[] =>
  records
    .map((r) => ({ ...r, days_left: daysUntil(r.retention_until), pending_destruction_request_id: pendingFor(r)?.request_id ?? null }))
    .filter((r) => r.days_left <= within_days && (!record_type || r.record_type === record_type))
    .sort((a, b) => a.days_left - b.days_left);

export function requestDestruction(record_type: "diagnosis" | "evidence", record_id: number): DestructionRequestRead {
  const r = records.find((x) => x.record_type === record_type && x.record_id === record_id);
  if (!r) throw new ApiError(404, "not_found", "Record not found.");
  if (pendingFor(r)) throw new ApiError(409, "already_requested", "A destruction request is already pending for this record.");
  const req: DestructionRequestRead = { request_id: 6 + requests.size, record_type, record_id, requested_by: 31, requested_at: now(), status: "pending", decided_by: null, decided_at: null, destruction_id: null };
  requests.set(req.request_id, req);
  return req;
}

export function decideDestruction(request_id: number, status: "approved" | "rejected"): DestructionRequestRead {
  const req = requests.get(request_id);
  if (!req) throw new ApiError(404, "not_found", `Request ${request_id} not found.`);
  const rec = records.find((x) => x.record_type === req.record_type && x.record_id === req.record_id)!;
  // DM-003: the database trigger refuses to delete a record before its retention date.
  if (status === "approved" && daysUntil(rec.retention_until) > 0)
    throw new ApiError(409, "retention_lock", `This ${rec.record_type} must be kept until ${rec.retention_until}. It cannot be destroyed yet.`);
  const decided = { ...req, status, decided_by: 31, decided_at: now() } as DestructionRequestRead;
  if (status === "approved") {
    // DM-004: delete the record and keep only a log row with IDs and the file hash, no clinical content.
    const log: DestructionLogRead = { destruction_id: destructionLogs.length + 1, record_type: rec.record_type, record_id: rec.record_id, file_sha256: rec.record_type === "evidence" ? "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855" : null, destroyed_at: now(), approved_by: 31, method: "secure_delete" };
    destructionLogs.unshift(log);
    records.splice(records.indexOf(rec), 1);
    decided.status = "done";
    decided.destruction_id = log.destruction_id;
  }
  requests.set(request_id, decided);
  return decided;
}

export const listDestructionLogs = (): Page<DestructionLogRead> => page(destructionLogs);

// ---------- Appointments ----------
export function listAppointments(q: { date?: string; doctor_id?: number; modality?: Modality }): Page<AppointmentRead> {
  const appt = (appointment_id: number, patient_id: number, start: string, end: string): AppointmentRead => ({
    appointment_id, patient_id, doctor: doctorBrief(1), patrol_car: null, crew: [],
    location: patients.find((p) => p.patient_id === patient_id)!.primary_location!.location,
    slot_id: null, care_request_id: null, modality: "Remote",
    scheduled_start: `${q.date ?? DEMO_DATE}T${start}:00+08:00`, scheduled_end: `${q.date ?? DEMO_DATE}T${end}:00+08:00`,
    triage_level: 3, status: "confirmed", updated_at: now(),
  });
  return page([appt(110, 1, "15:00", "15:30"), appt(111, 2, "15:30", "16:00"), appt(112, 3, "16:00", "16:30")]);
}

// ---------- Consent ----------
// Patient 1 has given everything; patient 2 agreed to the diagnosis but NOT to recording (demo of DM-007).
const consents = new Map<string, number>([["1:diagnosis", 1], ["1:recording", 2], ["2:diagnosis", 3]]);

export function getConsentStatus(patient_id: number, consent_type: ConsentType, appointment_id?: number): ConsentStatus {
  const id = consents.get(`${patient_id}:${consent_type}`) ?? null;
  return { patient_id, consent_type, appointment_id: appointment_id ?? null, active: id !== null, consent_id: id, checked_at: now() };
}

export function giveConsent(patient_id: number, body: ConsentCreate): ConsentRead {
  const consent_id = 100 + consents.size;
  consents.set(`${patient_id}:${body.consent_type}`, consent_id);
  return {
    consent_id, patient_id, appointment_id: body.appointment_id ?? null, consent_type: body.consent_type, purpose_code: body.purpose_code,
    given_by_name: body.given_by_name, relationship: body.relationship, method: body.method, given_at: now(), withdrawn_at: null, is_active: true,
  };
}

// ---------- Evidence upload ----------
export async function uploadDiagnosisEvidence(diagnosis_id: number, file: File, file_type: EvidenceFileType, captured_at: string): Promise<EvidenceFileRead> {
  // Compute the real SHA-256 in the browser so the demo shows a genuine fingerprint (the backend does this too, DM-010).
  const hash = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  const sha256 = [...new Uint8Array(hash)].map((b) => b.toString(16).padStart(2, "0")).join("");
  return {
    evidence_id: 40 + Math.floor(Math.random() * 50), diagnosis_id, appointment_id: null, uploaded_by: 11, file_type,
    mime_type: file.type || null, size_bytes: file.size, sha256, captured_at, stored_at: now(),
    integrity_status: "ok", last_verified_at: now(), retention_until: null, deleted: false,
  };
}
