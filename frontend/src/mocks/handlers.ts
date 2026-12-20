// Mock implementations of the API, used while the backend returns 501.
// Each function returns exactly what the real endpoint will return.
import { ApiError } from "@/lib/api";
import { isHomeVisit } from "@/lib/modality";
import type {
  AppointmentCreate, AppointmentRead, AppointmentUpdate, Role, UserCreate, UserRead, DoctorCreate, CrewMemberCreate, BookingOptionList, CareRequestCreate, CareRequestRead, CoverageGapReport,
  CoverageResult, DestructionRequestRead, DiagnosisCreate, DiagnosisRead, DiagnosisTimeline, DiagnosisTimelineEntry,
  ExpiringRecord, GraphEntityType, TrafficImpactCollection, TrafficFeedStatus, StatusChangeRead, SignatureRead, AccessLogRead, IntegrityCheckRead, Modality, DiagnosisStatus,
  ConsentStatus, ConsentType, ConsentCreate, ConsentRead, EvidenceFileRead, EvidenceFileType, DestructionLogRead,
  PatientCreate, PatientRead, PrivacyNoticeRead, NoticeAckRead, CrewAppointmentRead, CrewAssignmentRead, CrewMemberRead, PatrolCarRead, DoctorRead,
  SyncStatusSummary, SyncEventRead, ReconciliationReport, BackupRead, TravelEstimate, GraphNeighborhood, Page, PatrolCarPositionCollection, RouteSummary,
} from "@/lib/types";
import { DEMO_DATE, roadReports, areas, carBrief, carOneVisits, cars, doctorBrief, doctors, locById, locations, patients, routes, schedules } from "./data";
import { getAppointmentAlternatives } from "./realtime";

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
    geometry: { type: "Point", coordinates: simulatedGps(c) },
    properties: { patrol_car_id: c.patrol_car_id, plate_number: c.plate_number, status: c.status, last_seen_at: now(), active_route_id: c.active_route_id },
  })),
});

/** RT-013 demo: an en-route car creeps along its route, one step every 5 seconds. */
function simulatedGps(c: (typeof cars)[number]): [number, number] {
  const r = c.status === "en_route" ? routes.find((x) => x.route_id === c.active_route_id) : undefined;
  const line = (r?.geometry?.coordinates ?? []) as number[][];
  if (line.length < 2) return [c.lon, c.lat];
  const steps = 12, tick = Math.floor(Date.now() / 5000) % ((line.length - 1) * steps);
  const i = Math.floor(tick / steps), f = (tick % steps) / steps;
  return [line[i][0] + (line[i + 1][0] - line[i][0]) * f, line[i][1] + (line[i + 1][1] - line[i][1]) * f];
}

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

export function listRoutes(q: { patrol_car_id?: number; active_only?: boolean }): Page<RouteSummary> {
  return page(
    routes
      .filter((r) => (!q.patrol_car_id || r.patrol_car_id === q.patrol_car_id) && (!q.active_only || r.is_active))
      .sort((a, b) => b.version - a.version) // newest version first (an emergency or reassignment makes a new one)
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
  const visit = isHomeVisit(lastRequest?.modality ?? "Offline"); // only home visits need a car
  const day = lastRequest?.window_start.slice(0, 10) ?? DEMO_DATE;
  // Time windows: one slot per doctor and window (morning 08:30–12:00, afternoon 13:30–17:00).
  const slot = (slot_id: number, doctor_id: number, hhmm: string) => {
    const w = hhmm < "13:30" ? "morning" as const : "afternoon" as const;
    const [a, b] = w === "morning" ? ["08:30", "12:00"] : ["13:30", "17:00"];
    return {
      slot_id, doctor_id, starts_at: `${day}T${a}:00+08:00`, ends_at: `${day}T${b}:00+08:00`, slot_type: "regular" as const, is_free: true,
      setting: visit ? "home_visit" as const : "hospital" as const, time_window: w, capacity: visit ? 5 : 10, booked: 2,
    };
  };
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
    time_window: slot?.time_window ?? null, queue_number: isHomeVisit(req?.modality ?? "Offline") ? null : 3, now_serving: 1, eta: null, has_diagnosis: false,
    // v3: remote appointments get a video-call link from the hospital system (PAT-002)
    video_link: (req?.modality ?? "Offline") === "Remote" ? fakeMeetLink() : null,
  } as AppointmentRead;
}

function fakeMeetLink() {
  const part = (n: number) => Array.from({ length: n }, () => "abcdefghijkmnopqrstuvwxyz"[Math.floor(Math.random() * 25)]).join("");
  return `https://meet.google.com/${part(3)}-${part(4)}-${part(3)}`;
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
    video_link: (p.modality ?? "Remote") === "Remote" ? `https://meet.google.com/rec-ord-${p.diagnosis_id}` : null,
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
        doctor: doctorBrief(2), modality: "Offline", identity_check_method: "NHI card checked at the patient's home", treatment: "Lifestyle advice, daily BP log",
        medications: [{ medication_id: 2, drug_name: "Amlodipine", dose: "5 mg", frequency: "once daily", duration_days: 90 }],
      }),
      entry({
        diagnosis_id: 5, diagnosed_at: "2026-06-15T11:20:00+08:00", disease_name: "Type 2 diabetes mellitus", icd10_code: "E11.9",
        doctor: doctorBrief(1), modality: "Hospital", identity_check_method: "NHI card checked at the hospital counter", status: "current",
        treatment: "Diet advice, HbA1c in 3 months",
        medications: [{ medication_id: 3, drug_name: "Metformin", dose: "500 mg", frequency: "twice daily", duration_days: 90 }],
      }),
      entry({
        diagnosis_id: 1, diagnosed_at: "2019-12-20T16:00:00+08:00", disease_name: "Low back pain", icd10_code: "M54.5",
        doctor: doctorBrief(3), status: "past", treatment: "Physiotherapy referral",
      }),
  ].map((d) => ({ ...d, patient_id }));
}

export function getDiagnosis(diagnosis_id: number): DiagnosisRead {
  // Mock: records #1-#5 exist (shown for patient #1); anything else is "not found".
  if (diagnosis_id < 1 || diagnosis_id > 5) throw new ApiError(404, "not_found", `No medical record #${diagnosis_id}.`);
  return { diagnosis_id, patient_id: 1 } as unknown as DiagnosisRead;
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

type Rec = Omit<ExpiringRecord, "days_left" | "pending_destruction_request_id" | "patient_name">;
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
    .map((r) => ({
      ...r, days_left: daysUntil(r.retention_until), pending_destruction_request_id: pendingFor(r)?.request_id ?? null,
      patient_name: patients.find((p) => p.patient_id === r.patient_id)?.full_name ?? `Patient #${r.patient_id}`,
    }))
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
/** Like the time-windows backend: each visit gets its window (scheduled_* = the window's bounds), a queue
 *  number per doctor and window (home visits: route order = the original visit time), now_serving and,
 *  for home visits, the ETA (the original visit time). Queue order: morning first, then by number. */
function withWindows(rows: AppointmentRead[]): AppointmentRead[] {
  const out = rows.map((a) => {
    if (a.time_window) return a;
    const start = a.scheduled_start.slice(11, 16), day = a.scheduled_start.slice(0, 10);
    const w = start < "13:30" ? "morning" as const : "afternoon" as const;
    const [s, e] = w === "morning" ? ["08:30", "12:00"] : ["13:30", "17:00"];
    return { ...a, time_window: w, scheduled_start: `${day}T${s}:00+08:00`, scheduled_end: `${day}T${e}:00+08:00`,
      eta: isHomeVisit(a.modality) ? a.scheduled_start : null, has_diagnosis: false, _t: a.scheduled_start } as AppointmentRead & { _t: string };
  });
  const live = (a: AppointmentRead) => a.status === "requested" || a.status === "confirmed" || a.status === "done";
  const key = (a: AppointmentRead) => `${a.doctor.doctor_id}|${a.scheduled_start}`;
  const groups = new Map<string, (AppointmentRead & { _t?: string })[]>();
  for (const a of out) if (live(a)) groups.set(key(a), [...(groups.get(key(a)) ?? []), a]);
  for (const g of groups.values()) {
    g.sort((x, y) => (x._t ?? "").localeCompare(y._t ?? ""));
    g.forEach((a, i) => { a.queue_number = i + 1; });
    const waiting = g.filter((a) => a.status !== "done").map((a) => a.queue_number!);
    g.forEach((a) => { a.now_serving = waiting.length ? Math.min(...waiting) : null; });
  }
  for (const a of out) if (!live(a)) { a.queue_number = null; a.now_serving = null; }
  return out.map(({ _t, ...a }: AppointmentRead & { _t?: string }) => { void _t; return a as AppointmentRead; })
    .sort((x, y) => x.scheduled_start.localeCompare(y.scheduled_start) || (x.queue_number ?? 99) - (y.queue_number ?? 99));
}

export function listAppointments(q: { date?: string; doctor_id?: number; patient_id?: number; patrol_car_id?: number; modality?: Modality; hide_cancelled?: boolean }): Page<AppointmentRead> {
  const appt = (appointment_id: number, patient_id: number, start: string, end: string, modality: Modality = "Remote"): AppointmentRead => ({
    appointment_id, patient_id, doctor: doctorBrief(1), patrol_car: null, crew: [],
    location: patients.find((p) => p.patient_id === patient_id)!.primary_location!.location,
    slot_id: null, care_request_id: null, modality,
    scheduled_start: `${q.date ?? DEMO_DATE}T${start}:00+08:00`, scheduled_end: `${q.date ?? DEMO_DATE}T${end}:00+08:00`,
    triage_level: 3, status: "confirmed", updated_at: now(),
    video_link: modality === "Remote" ? `https://meet.google.com/abc-defg-${appointment_id}` : null,
  }) as AppointmentRead;
  if (q.patrol_car_id) {
    // a car's home visits for the day (used for booked times on the route panel)
    if (q.patrol_car_id !== 1) return page([]);
    return page(carOneVisits.map((v) => ({
      ...appt(v.appointment_id, v.patient_id, v.booked, `${v.booked.slice(0, 2)}:30`, "Offline"),
      location: locById(v.location_id), patrol_car: carBrief(1),
    })));
  }
  const all = [
    appt(113, 6, "09:30", "10:00", "Hospital"),
    appt(114, 4, "10:30", "11:00", "Offline"),
    appt(110, 1, "15:30", "16:00"), appt(111, 2, "16:00", "16:30"), appt(112, 3, "16:30", "17:00"), // after his 15:00 home visit
  ];
  return page(withWindows([...all, ...extraAppts]
    .map((a) => ({ ...a, ...(apptChanges.get(a.appointment_id) ?? {}) }) as AppointmentRead)
    .filter((a) => (!q.modality || a.modality === q.modality) && (!q.patient_id || a.patient_id === q.patient_id))
    .filter((a) => !q.hide_cancelled || (a.status !== "cancelled" && a.status !== "rescheduled"))));
}

// Cancel / reschedule (story 23): remembered for this browser session.
const apptChanges = new Map<number, Partial<AppointmentRead>>();
const extraAppts: AppointmentRead[] = [];
export function updateAppointment(appointment_id: number, body: AppointmentUpdate): AppointmentRead {
  const old = listAppointments({}).items.find((a) => a.appointment_id === appointment_id);
  if (!old) throw new ApiError(404, "not_found", "Appointment not found");
  if (body.slot_id) {
    const o = getAppointmentAlternatives(appointment_id).options.find((x) => x.slot.slot_id === body.slot_id);
    if (!o) throw new ApiError(409, "slot_taken", "That time was just taken. Please choose another.");
    apptChanges.set(appointment_id, { status: "rescheduled" });
    const fresh = { ...old, appointment_id: 200 + extraAppts.length, doctor: o.doctor, slot_id: o.slot.slot_id, scheduled_start: o.slot.starts_at, scheduled_end: o.slot.ends_at, patrol_car: o.patrol_car ?? null, status: "confirmed", updated_at: now() } as AppointmentRead;
    extraAppts.push(fresh);
    return fresh;
  }
  apptChanges.set(appointment_id, { ...(apptChanges.get(appointment_id) ?? {}), ...(body.status ? { status: body.status } : {}) });
  return { ...old, ...apptChanges.get(appointment_id) } as AppointmentRead;
}

// ---------- Consent (RD-006, DM-007) ----------
// Patient 1 has given everything; patient 2 agreed to the diagnosis but NOT to recording (demo of DM-007).
const PURPOSE_OF: Record<ConsentType, string> = { diagnosis: "clinical_record", recording: "recording", sharing: "sharing" };
const consentRecords: ConsentRead[] = [];
const seedConsent = (patient_id: number, consent_type: ConsentType, given_at: string) =>
  consentRecords.push({
    consent_id: consentRecords.length + 1, patient_id, appointment_id: null, consent_type, purpose_code: PURPOSE_OF[consent_type],
    given_by_name: patients.find((p) => p.patient_id === patient_id)!.full_name, relationship: "self", method: "checkbox",
    given_at, withdrawn_at: null, is_active: true,
  });
seedConsent(1, "diagnosis", "2026-11-01T10:00:00+08:00");
seedConsent(1, "recording", "2026-11-01T10:01:00+08:00");
seedConsent(2, "diagnosis", "2026-11-03T14:20:00+08:00");

const activeConsent = (patient_id: number, type: ConsentType) =>
  consentRecords.find((c) => c.patient_id === patient_id && c.consent_type === type && c.is_active);

export function getConsentStatus(patient_id: number, consent_type: ConsentType, appointment_id?: number): ConsentStatus {
  const c = activeConsent(patient_id, consent_type);
  return { patient_id, consent_type, appointment_id: appointment_id ?? null, active: !!c, consent_id: c?.consent_id ?? null, checked_at: now() };
}

export const listConsents = (patient_id: number): ConsentRead[] =>
  consentRecords.filter((c) => c.patient_id === patient_id).sort((a, b) => b.given_at.localeCompare(a.given_at));

export function giveConsent(patient_id: number, body: ConsentCreate): ConsentRead {
  if (activeConsent(patient_id, body.consent_type)) throw new ApiError(409, "already_given", `Active ${body.consent_type} consent already exists.`);
  const c: ConsentRead = {
    consent_id: consentRecords.length + 1, patient_id, appointment_id: body.appointment_id ?? null, consent_type: body.consent_type,
    purpose_code: body.purpose_code, given_by_name: body.given_by_name, relationship: body.relationship, method: body.method,
    given_at: now(), withdrawn_at: null, is_active: true,
  };
  consentRecords.push(c);
  return c;
}

export function withdrawConsent(patient_id: number, consent_id: number): ConsentRead {
  const c = consentRecords.find((x) => x.consent_id === consent_id && x.patient_id === patient_id);
  if (!c) throw new ApiError(404, "not_found", "Consent not found.");
  c.withdrawn_at = now();
  c.is_active = false;
  return c;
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

// ---------- Auth + reference data ----------
// Same demo accounts as the team's seed data (password demo1234). Mock data only has a few people,
// so the mock accepts pt01-pt06, dr01-dr03 and crew01.
export function login(username: string, password: string) {
  const u = username.trim().toLowerCase();
  if (password !== "demo1234") throw new ApiError(401, "invalid_credentials", "Wrong username or password.");
  const num = (prefix: string, max: number) => {
    const m = u.match(new RegExp(`^${prefix}(\\d{2})$`));
    const n = m ? Number(m[1]) : 0;
    return n >= 1 && n <= max ? n : null;
  };
  const base = { patient_id: null as number | null, doctor_id: null as number | null, crew_member_id: null as number | null };
  let user: { username: string; role: "admin" | "custodian" | "doctor" | "crew" | "patient" } & typeof base;
  if (u === "admin" || u === "custodian") user = { username: u, role: u, ...base };
  else if (num("dr", 3)) user = { username: u, role: "doctor", ...base, doctor_id: num("dr", 3) };
  else if (num("crew", 1)) user = { username: u, role: "crew", ...base, crew_member_id: num("crew", 1) };
  else if (num("pt", 6)) user = { username: u, role: "patient", ...base, patient_id: num("pt", 6) };
  else throw new ApiError(401, "invalid_credentials", "Wrong username or password.");
  return { access_token: `mock-token-${u}`, user };
}

export const listSpecialties = () => [
  { specialty_code: "GEN", name: "General" },
  { specialty_code: "GER", name: "Geriatrics" },
  { specialty_code: "CARD", name: "Cardiology" },
  { specialty_code: "RESP", name: "Pulmonology" },
  { specialty_code: "WOUND", name: "Wound care" },
  { specialty_code: "PALL", name: "Palliative care" },
];

export const getEmergencyContact = () => ({ phone: "03-5326151" });

// ---------- Traffic (RT-001, RT-004) ----------
// One slowdown on Guangfu Rd. on car 1's morning route: it is why stop 2 is 6 minutes late.
export const getTrafficImpacts = (): TrafficImpactCollection => ({
  type: "FeatureCollection",
  features: [{
    type: "Feature", id: 1,
    geometry: { type: "LineString", coordinates: [[120.982, 24.791], [120.990, 24.795]] },
    properties: { traffic_event_id: 1, event_type: "congestion", is_blocked: false, ends_at: `${DEMO_DATE}T11:00:00+08:00`, affected_route_ids: [1], affected_patrol_car_ids: [1], affected_appointment_ids: [101] },
  }, ...roadReports.map((r) => ({
    type: "Feature", id: r.id, geometry: { type: "LineString", coordinates: r.coords },
    properties: { traffic_event_id: r.id, event_type: r.type, is_blocked: r.blocked, ends_at: r.ends_at, affected_route_ids: [], affected_patrol_car_ids: [], affected_appointment_ids: [] },
  }))],
} as unknown as TrafficImpactCollection);

export const listClinics = () => page([{ clinic_id: 1, name: "Ignis & Terra Health", phone: "03-555-0100", location_id: 10 }]);
export const getLocation = (id: number) => locById(id);

export const getTrafficFeedStatus = (): TrafficFeedStatus => ({
  source: "simulated", interval_minutes: 5, last_observed_at: now(), edges_with_live_speed: 42, active_tdx_events: 0, is_stale: false,
} as unknown as TrafficFeedStatus);

// ---------- Patient registration + privacy notice (PAT-001, DM-008) ----------
const NOTICE: PrivacyNoticeRead = {
  notice_version: 1, published_at: "2026-11-01T09:00:00+08:00",
  body: [
    "Ignis & Terra Health collects your name, contact details, home location, national ID (stored only as a fingerprint) and medical information.",
    "We use it to schedule care (hospital, home visit or video), to keep your medical record, and to meet Taiwan's medical record laws.",
    "Medical records are kept for at least 7 years (minors: until 7 years after turning 18) and then destroyed with a custodian's approval.",
    "Only staff involved in your care can open your records, and every access is logged. Video or photos are recorded only with your consent.",
    "You can see your records and who opened them, and withdraw consent for recording or sharing at any time (Personal Data Protection Act).",
  ].join("\n\n"),
};
export const listPrivacyNotices = (): PrivacyNoticeRead[] => [NOTICE];

export function createPatient(body: PatientCreate): PatientRead {
  if (body.privacy_notice_version !== NOTICE.notice_version) throw new ApiError(422, "notice_required", "The privacy notice must be acknowledged first.");
  const id = Math.max(...patients.map((p) => p.patient_id)) + 1;
  const location = body.home_location?.geometry
    ? { location_id: 100 + id, address: body.home_location.address ?? null, location_type: "home" as const, geometry: body.home_location.geometry, updated_at: now() }
    : null;
  if (location) locations.push(location);
  const p: PatientRead = {
    patient_id: id, full_name: body.full_name, birth_date: body.birth_date, phone: body.phone ?? null, email: body.email ?? null,
    emergency_contact_name: body.emergency_contact_name ?? null, emergency_contact_phone: body.emergency_contact_phone ?? null,
    guardian_name: body.guardian_name ?? null, guardian_phone: body.guardian_phone ?? null,
    has_national_id: !!body.national_id, identity_verified_at: null,
    primary_location: location ? { patient_location_id: 100 + id, patient_id: id, location, label: "Home", is_primary: true, valid_from: now(), valid_to: null } : null,
    updated_at: now(),
  };
  patients.push(p);
  return p;
}

export const acknowledgeNotice = (patient_id: number, notice_version: number): NoticeAckRead => ({ ack_id: Date.now(), patient_id, notice_version, acknowledged_at: now() });

// ---------- Patient symptom uploads (RD-008) ----------
const apptEvidence = new Map<number, EvidenceFileRead[]>();
export const listAppointmentEvidence = (appointment_id: number) => apptEvidence.get(appointment_id) ?? [];
export async function uploadAppointmentEvidence(appointment_id: number, file: File, file_type: EvidenceFileType, captured_at: string): Promise<EvidenceFileRead> {
  const f = { ...(await uploadDiagnosisEvidence(0, file, file_type, captured_at)), diagnosis_id: null, appointment_id, uploaded_by: 21 };
  apptEvidence.set(appointment_id, [...(apptEvidence.get(appointment_id) ?? []), f]);
  return f;
}

// ---------- Crew (SD-005) ----------
export const listMyCrewVisits = (date: string): Page<CrewAppointmentRead> =>
  page(carOneVisits.map((v) => ({
    appointment_id: v.appointment_id, patrol_car: carBrief(1), location: locById(v.location_id),
    scheduled_start: `${date}T${v.booked}:00+08:00`, scheduled_end: `${date}T${v.booked.slice(0, 2)}:30:00+08:00`, status: "confirmed" as const,
  })));

export function getTravelEstimate(patrol_car_id: number, location_id: number): TravelEstimate {
  const c = cars.find((x) => x.patrol_car_id === patrol_car_id)!;
  const [lon, lat] = locById(location_id).geometry.coordinates as number[];
  const km = Math.hypot((lon - c.lon) * 101, (lat - c.lat) * 111) * 1.35; // road ≈ 1.35 × straight line
  return {
    patrol_car: carBrief(patrol_car_id), origin: { type: "Point", coordinates: [c.lon, c.lat] }, destination: { type: "Point", coordinates: [lon, lat] },
    destination_location_id: location_id, distance_km: Math.round(km * 10) / 10, travel_minutes: Math.max(2, Math.round(km * 2.4)),
    uses_live_traffic: false, computed_at: now(),
    geometry: { type: "LineString", coordinates: [[c.lon, c.lat], [lon, lat]] },
  } as TravelEstimate;
}

// ---------- Administration (ADM-001, ADM-002) ----------
const crew: CrewMemberRead[] = [
  { crew_member_id: 1, full_name: "Lai Chun-hung", role: "driver", license_no: "DRV-0001", phone: "0922-000-001", status: "active", updated_at: now() },
  { crew_member_id: 2, full_name: "Tsai Mei-ling", role: "nurse", license_no: "RN-0002", phone: "0922-000-002", status: "active", updated_at: now() },
  { crew_member_id: 3, full_name: "Kuo Wei-jie", role: "driver", license_no: "DRV-0003", phone: "0922-000-003", status: "active", updated_at: now() },
  { crew_member_id: 4, full_name: "Hsieh Ya-wen", role: "paramedic", license_no: "PM-0004", phone: "0922-000-004", status: "active", updated_at: now() },
  { crew_member_id: 5, full_name: "Lu Chien-ming", role: "driver", license_no: "DRV-0005", phone: "0922-000-005", status: "inactive", updated_at: now() },
];
export const listCrewMembers = () => page(crew);
export const listCrewAssignments = (): Page<CrewAssignmentRead> => page([
  { assignment_id: 1, patrol_car_id: 1, crew_member_id: 1, shift_start: `${DEMO_DATE}T08:00:00+08:00`, shift_end: `${DEMO_DATE}T17:00:00+08:00`, updated_at: now() },
  { assignment_id: 2, patrol_car_id: 1, crew_member_id: 2, shift_start: `${DEMO_DATE}T08:00:00+08:00`, shift_end: `${DEMO_DATE}T17:00:00+08:00`, updated_at: now() },
  { assignment_id: 3, patrol_car_id: 2, crew_member_id: 3, shift_start: `${DEMO_DATE}T08:00:00+08:00`, shift_end: `${DEMO_DATE}T17:00:00+08:00`, updated_at: now() },
  { assignment_id: 4, patrol_car_id: 3, crew_member_id: 4, shift_start: `${DEMO_DATE}T08:00:00+08:00`, shift_end: `${DEMO_DATE}T17:00:00+08:00`, updated_at: now() },
]);
export const listPatrolCars = (): Page<PatrolCarRead> => page(cars.map((c) => ({
  patrol_car_id: c.patrol_car_id, plate_number: c.plate_number, vehicle_model: "Toyota HiAce (medical)", status: c.status,
  current_position: { type: "Point", coordinates: [c.lon, c.lat] }, last_seen_at: now(), depot_location_id: 10, updated_at: now(),
}) as PatrolCarRead));
export const listDoctors = (): Page<DoctorRead> => page(doctors.map((d) => ({
  ...d, license_no: `SYN-DOC-${String(d.doctor_id).padStart(4, "0")}`, phone: null, email: `dr${String(d.doctor_id).padStart(2, "0")}@ignis-terra.example`, updated_at: now(),
}) as DoctorRead));

export function listDayVisits(date: string, area_id?: number): Page<AppointmentRead> {
  const crewOf = (car: number) => listCrewAssignments().items.filter((a) => a.patrol_car_id === car)
    .map((a) => { const m = crew.find((c) => c.crew_member_id === a.crew_member_id)!; return { crew_member_id: m.crew_member_id, full_name: m.full_name, role: m.role }; });
  const carVisits = listAppointments({ date, patrol_car_id: 1 }).items.map((a) => ({ ...a, crew: crewOf(1) }));
  const others = listAppointments({ date }).items.filter((a) => !carVisits.some((c) => c.appointment_id === a.appointment_id));
  const inThisArea = (a: AppointmentRead) => !area_id || inArea(a.location.geometry.coordinates[0] as number, a.location.geometry.coordinates[1] as number, area_id);
  return page([...carVisits, ...others].filter(inThisArea).sort((a, b) => a.scheduled_start.localeCompare(b.scheduled_start)));
}

// ---------- Graph sync + backups (GFR-004..006, DM-009) ----------
export const getSyncStatus = (): SyncStatusSummary => ({ pending: 2, done: 1548, failed: 1, oldest_pending_at: now(), last_processed_at: now(), lag_seconds: 3.2 });
const syncEvents: SyncEventRead[] = [
  { event_id: 1551, entity: "appointment", entity_id: "900", op: "upsert", status: "pending", attempts: 0, last_error: null, created_at: now(), processed_at: null },
  { event_id: 1550, entity: "patient_location", entity_id: "57", op: "upsert", status: "pending", attempts: 0, last_error: null, created_at: now(), processed_at: null },
  { event_id: 1549, entity: "route", entity_id: "12", op: "upsert", status: "failed", attempts: 3, last_error: "Neo4j unavailable: connection timed out", created_at: "2026-12-10T22:14:00+08:00", processed_at: null },
] as SyncEventRead[];
export const listSyncEvents = (status?: string) => page(syncEvents.filter((e) => !status || e.status === status));
export const runReconciliation = (requeue: boolean): ReconciliationReport => ({
  started_at: now(), finished_at: now(), requeued_events: requeue ? 2 : 0,
  labels: [
    { label: "Patient", postgres_count: 40, graph_count: 40, missing_in_graph: [], orphaned_in_graph: [], duplicated_in_graph: [], invalid_keys_in_graph: [] },
    { label: "Appointment", postgres_count: 213, graph_count: 212, missing_in_graph: ["900"], orphaned_in_graph: [], duplicated_in_graph: [], invalid_keys_in_graph: [] },
    { label: "Route", postgres_count: 9, graph_count: 8, missing_in_graph: ["12"], orphaned_in_graph: [], duplicated_in_graph: [], invalid_keys_in_graph: [] },
  ],
  relationships: [{ type: "SERVED_BY", missing_in_graph: 1, orphaned_in_graph: 0, duplicated_in_graph: [], invalid_keys_in_graph: [], wrong_endpoints_in_graph: [], outdated_source_ids_in_graph: [] }],
} as ReconciliationReport);
const backups: BackupRead[] = [3, 2, 1].map((n) => ({
  backup_id: n, started_at: `2026-12-${String(8 + n).padStart(2, "0")}T03:00:00+08:00`, finished_at: `2026-12-${String(8 + n).padStart(2, "0")}T03:02:41+08:00`,
  target_uri: `file:///data/backups/backup_${n}.tar.gz`, size_bytes: 48_000_000 + n * 1_200_000, checksum: `sha256:${"ab12cd34".repeat(8)}`, status: "ok" as const,
}));
export const listBackups = () => page(backups);
export function startBackup(): BackupRead {
  const b: BackupRead = { backup_id: backups.length + 1, started_at: now(), finished_at: now(), target_uri: `file:///data/backups/backup_${backups.length + 1}.tar.gz`, size_bytes: 52_100_000, checksum: `sha256:${"ef56ab78".repeat(8)}`, status: "ok" };
  backups.unshift(b);
  return b;
}

// ---------- Login accounts (SY-002) ----------
const users: UserRead[] = [
  { user_id: 1, username: "admin", role: "admin", is_active: true, updated_at: "2026-12-01T09:00:00+08:00" },
  { user_id: 2, username: "custodian", role: "custodian", is_active: true, updated_at: "2026-12-01T09:00:00+08:00" },
  ...[1, 2, 3].map((d) => ({ user_id: 10 + d, username: `dr0${d}`, role: "doctor" as Role, doctor_id: d, is_active: true, updated_at: "2026-12-01T09:00:00+08:00" })),
  { user_id: 20, username: "crew01", role: "crew", crew_member_id: 1, is_active: true, updated_at: "2026-12-01T09:00:00+08:00" },
  ...[1, 2, 3, 4, 5, 6].map((p) => ({ user_id: 30 + p, username: `pt0${p}`, role: "patient" as Role, patient_id: p, is_active: true, updated_at: "2026-12-01T09:00:00+08:00" })),
];
export const listUsers = (role?: Role) => page(users.filter((u) => !role || u.role === role));
export function createUser(body: UserCreate): UserRead {
  if (users.some((u) => u.username === body.username)) throw new ApiError(409, "username_taken", `The username ${body.username} is already taken.`);
  const linked = users.find((u) => (body.doctor_id && u.doctor_id === body.doctor_id) || (body.crew_member_id && u.crew_member_id === body.crew_member_id) || (body.patient_id && u.patient_id === body.patient_id));
  if (linked) throw new ApiError(409, "account_exists", `This person already has the account ${linked.username}.`);
  const u: UserRead = { user_id: 100 + users.length, username: body.username, role: body.role, doctor_id: body.doctor_id ?? null, crew_member_id: body.crew_member_id ?? null, patient_id: body.patient_id ?? null, is_active: true, updated_at: now() };
  users.push(u);
  return u;
}

// ---------- New staff (ADM-002) ----------
export function createDoctor(body: DoctorCreate): DoctorRead {
  const doctor_id = Math.max(...doctors.map((d) => d.doctor_id)) + 1;
  doctors.push({ doctor_id, full_name: body.full_name, specialty_code: body.specialty_code, clinic_id: body.clinic_id, practice_area_id: body.practice_area_id ?? null });
  return { doctor_id, ...body, phone: body.phone ?? null, email: body.email ?? null, practice_area_id: body.practice_area_id ?? null, updated_at: now() } as DoctorRead;
}
export function createCrewMember(body: CrewMemberCreate): CrewMemberRead {
  const m = { crew_member_id: Math.max(...crew.map((c) => c.crew_member_id)) + 1, full_name: body.full_name, role: body.role, license_no: body.license_no ?? null, phone: body.phone ?? null, status: "active", updated_at: now() } as CrewMemberRead;
  crew.push(m);
  return m;
}

// ---------- Who is signed in (top bar) ----------
export function getMe() {
  const s = typeof window === "undefined" ? null : JSON.parse(localStorage.getItem("session") ?? "null");
  const u = users.find((x) => x.username === s?.username);
  return { user_id: u?.user_id ?? 1, username: s?.username ?? "admin", role: s?.role ?? "admin", patient_id: s?.patient_id ?? null, doctor_id: s?.doctor_id ?? null, crew_member_id: s?.crew_member_id ?? null };
}
export function getDoctor(id: number): DoctorRead {
  const d = listDoctors().items.find((x) => x.doctor_id === id);
  if (!d) throw new ApiError(404, "not_found", "Doctor not found");
  return d;
}
export function getCrewMember(id: number): CrewMemberRead {
  const c = listCrewMembers().items.find((x) => x.crew_member_id === id);
  if (!c) throw new ApiError(404, "not_found", "Crew member not found");
  return c;
}

// ---------- Patient sign-up (PAT-001) ----------
export function signUp(body: import("@/lib/api").SignUpBody) {
  if (users.some((u) => u.username === body.username.trim().toLowerCase())) throw new ApiError(409, "username_taken", "That username is already taken.");
  if (body.privacy_notice_version !== NOTICE.notice_version) throw new ApiError(409, "privacy_notice_outdated", "A newer privacy notice was published.");
  const patient_id = Math.max(...patients.map((p) => p.patient_id)) + 1;
  users.push({ user_id: 100 + users.length, username: body.username.trim().toLowerCase(), role: "patient", patient_id, is_active: true, updated_at: now() });
  return { access_token: `mock-${patient_id}`, user: { username: body.username.trim().toLowerCase(), role: "patient" as Role, patient_id, doctor_id: null, crew_member_id: null } };
}
