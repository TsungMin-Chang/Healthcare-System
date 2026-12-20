// One function per backend endpoint. While the backend still returns 501,
// NEXT_PUBLIC_USE_MOCK=true (the default) returns mock data from src/mocks.
// Set NEXT_PUBLIC_USE_MOCK=false in .env.local to call the real FastAPI backend
// (Next.js forwards /api/* to http://localhost:8000, see next.config.ts).
import * as mock from "@/mocks/handlers";
import * as rt from "@/mocks/realtime";
import * as setup from "@/mocks/setup";
import { readSession, type Session } from "./session";
import type {
  AppointmentCreate, AppointmentUpdate, LocationRead, UserCreate, UserRead, DoctorCreate, CrewMemberCreate, AppointmentRead, AreaRead, BookingOptionList, CareRequestCreate, CareRequestRead,
  CoverageGapReport, CoverageResult, DestructionRequestRead, DiagnosisCreate, DiagnosisRead, DiagnosisTimeline,
  ExpiringRecord, GraphEntityType, GraphNeighborhood, Page, PatientRead, PatrolCarPositionCollection, Role,
  RouteRead, RouteSummary, StatusChangeRead, SignatureRead, AccessLogRead, IntegrityCheckRead, Modality, DiagnosisStatus,
  ConsentStatus, ConsentType, ConsentCreate, ConsentRead, EvidenceFileRead, EvidenceFileType, DestructionLogRead, TrafficImpactCollection, TrafficFeedStatus,
  PatientCreate, PrivacyNoticeRead, NoticeAckRead, CrewAppointmentRead, CrewAssignmentRead, CrewMemberRead, PatrolCarRead, DoctorRead,
  SyncStatusSummary, SyncEventRead, ReconciliationReport, BackupRead, TravelEstimate,
  AlertStatus, EmergencyAlertRead, EmergencyAlertCreate, DispatchRead, DispatchUpdateRead, CrewDispatchRead, UrgencyLevel,
  UrgentDoctorCandidateList, DoctorAssignmentCreate, DoctorAssignmentRead, ResourceType, ResourceUnavailabilityCreate,
  ResourceUnavailabilityRead, ResourceUnavailabilityCreated, ReassignmentProposal, ReassignmentRead, NotificationRead,
  NotificationUpdate, PlanChangeRead, SlotRead, PlanTrigger,
  PatientUpdate, PatientLocationCreate, PatientLocationRead, DoctorAvailabilityCreate, DoctorAvailabilityRead, PatrolCarCreate,
  PatrolScheduleCreate, PatrolScheduleRead, EquipmentRead, CarEquipmentCreate, CarEquipmentRead, CrewAssignmentCreate,
  UnsignedDiagnosis, TrafficEventCreate, TrafficEventRead,
} from "./types";

export const USE_MOCK = process.env.NEXT_PUBLIC_USE_MOCK !== "false";

/** Plain-language messages for backend error codes the user can run into while booking. */
const FRIENDLY: Record<string, string> = {
  window_full: "This time window is full. Please choose another one.",
  window_started: "Home visits for this window can no longer be booked. Please choose a later window.",
};

/** Error in the backend's RFC 9457 "problem details" format. */
export class ApiError extends Error {
  constructor(public status: number, public code: string | undefined, detail: string) {
    super(detail);
  }
}

function currentToken(): string | undefined {
  return readSession()?.token;
}

type Query = Record<string, string | number | boolean | undefined | null>;

async function call<T>(
  path: string,
  opts: { method?: string; query?: Query; body?: unknown; mock: () => T | Promise<T> },
): Promise<T> {
  if (USE_MOCK) {
    await new Promise((r) => setTimeout(r, 200)); // feel like a network call
    return structuredClone(await opts.mock());
  }
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(opts.query ?? {})) if (v !== undefined && v !== null) qs.set(k, String(v));
  const token = currentToken();
  const res = await fetch(`/api${path}${qs.size ? `?${qs}` : ""}`, {
    method: opts.method ?? "GET",
    headers: {
      ...(opts.body !== undefined ? { "Content-Type": "application/json" } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  if (!res.ok) {
    const p = await res.json().catch(() => ({}));
    if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/")) {
      // token expired: back to the login page
      localStorage.removeItem("session");
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- not a component, no router here
      window.location.href = "/login";
    }
    throw new ApiError(res.status, p.code, FRIENDLY[p.code as string] ?? p.detail ?? p.title ?? `HTTP ${res.status}`);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

// ---------- Auth (SY-002) ----------
type TokenResponse = { access_token: string; user: { username: string; role: Role; patient_id: number | null; doctor_id: number | null; crew_member_id: number | null } };
export async function login(username: string, password: string): Promise<Session> {
  const r = await call<TokenResponse>("/auth/login", { method: "POST", body: { username, password }, mock: () => mock.login(username, password) });
  return { token: r.access_token, ...r.user };
}
export const logout = () => call<void>("/auth/logout", { method: "POST", mock: () => undefined });
/** PAT-001: a patient creates their own account ("Create an account"). Answers like a login: signed in at once. */
export type SignUpBody = {
  username: string; password: string; full_name: string; birth_date: string;
  phone?: string | null; email?: string | null; emergency_contact_name?: string | null; emergency_contact_phone?: string | null;
  guardian_name?: string | null; guardian_phone?: string | null; privacy_notice_version: number;
  home_location?: { address?: string | null; location_type: "home"; geometry?: { type: "Point"; coordinates: [number, number] } | null } | null;
};
export async function signUp(body: SignUpBody): Promise<Session> {
  const r = await call<TokenResponse>("/auth/sign-up", { method: "POST", body, mock: () => mock.signUp(body) });
  return { token: r.access_token, ...r.user };
}
export type Me = { user_id: number; username: string; role: Role; patient_id?: number | null; doctor_id?: number | null; crew_member_id?: number | null };
export const getMe = () => call<Me>("/auth/me", { mock: () => mock.getMe() });
export const getDoctor = (doctor_id: number) => call<DoctorRead>(`/doctors/${doctor_id}`, { mock: () => mock.getDoctor(doctor_id) });
/** Admin only on the backend: a crew member's own login gets 403 (the top bar then shows the username). */
export const getCrewMember = (crew_member_id: number) => call<CrewMemberRead>(`/crew-members/${crew_member_id}`, { mock: () => mock.getCrewMember(crew_member_id) });

// ---------- Reference data ----------
export type Specialty = { specialty_code: string; name: string };
export const listSpecialties = () => call<Specialty[]>("/specialties", { mock: mock.listSpecialties });
export const getEmergencyContact = () => call<{ phone: string }>("/emergency-contact", { mock: mock.getEmergencyContact });

// ---------- Spatial (SD) ----------
export const listAreas = () => call<Page<AreaRead>>("/areas", { query: { limit: 100 }, mock: mock.listAreas });
export const getCarPositions = () =>
  call<PatrolCarPositionCollection>("/patrol-car-positions", { mock: mock.getCarPositions });
export const getCoverage = (q: { patient_id?: number; location_id?: number; at: string }) =>
  call<CoverageResult>("/coverages", { query: q, mock: () => mock.getCoverage(q) });
export const listRoutes = (q: { route_date?: string; patrol_car_id?: number; active_only?: boolean }) =>
  call<Page<RouteSummary>>("/routes", { query: q, mock: () => mock.listRoutes(q) });
/** SD-003: plan (or re-plan) a car's visits in one area on one day; a re-plan is a new version. */
export const planRoute = (body: { route_date: string; area_id: number; patrol_car_id: number }) =>
  call<RouteRead>("/routes", { method: "POST", body, mock: () => mock.getRoute(1) });
export const getRoute = (route_id: number) =>
  call<RouteRead>(`/routes/${route_id}`, { mock: () => mock.getRoute(route_id) });
export const getCoverageGaps = (date: string) =>
  call<CoverageGapReport>("/coverage-gaps", { query: { date }, mock: () => mock.getCoverageGaps(date) });

export const getTrafficImpacts = () => call<TrafficImpactCollection>("/traffic-impacts", { mock: mock.getTrafficImpacts });
export const getTrafficFeedStatus = () => call<TrafficFeedStatus>("/traffic-feed/status", { mock: mock.getTrafficFeedStatus });
/** Ask the backend to fetch TDX now. Not used by the Live map: the backend fetches by itself when the status is read. */
export const refreshTrafficFeed = () =>
  call<{ accepted_at: string }>("/traffic-feed/refreshes", { method: "POST", mock: () => ({ accepted_at: new Date().toISOString() }) });
export type Clinic = { clinic_id: number; name: string; phone?: string | null; location_id: number };
export const listClinics = () => call<Page<Clinic> | Clinic[]>("/clinics", { query: { limit: 50 }, mock: mock.listClinics });
export const getLocation = (location_id: number) => call<LocationRead>(`/locations/${location_id}`, { mock: () => mock.getLocation(location_id) });

// ---------- Patients ----------
// The backend's list leaves out each patient's home (primary_location); GET /patients/{id} has it.
// Fill it in once and keep it for a minute, so maps and "at home" forms work.
let patientCache: { at: number; page: Page<PatientRead> } | null = null;
export async function listPatients(): Promise<Page<PatientRead>> {
  if (patientCache && Date.now() - patientCache.at < 60_000) return structuredClone(patientCache.page);
  const page = await call<Page<PatientRead>>("/patients", { query: { limit: 100 }, mock: mock.listPatients });
  if (!USE_MOCK) {
    // 6 at a time with one retry: 40 requests at once overload the backend's database pool (HTTP 500).
    const one = (p: PatientRead) => call<PatientRead>(`/patients/${p.patient_id}`, { mock: () => p });
    const filled: PatientRead[] = [];
    for (let i = 0; i < page.items.length; i += 6) {
      filled.push(...await Promise.all(page.items.slice(i, i + 6).map((p) =>
        p.primary_location ? p : one(p).catch(() => one(p)).catch(() => p))));
    }
    page.items = filled;
  }
  patientCache = { at: Date.now(), page };
  return structuredClone(page);
}

// ---------- Scheduling + graph (GFR) ----------
export const createCareRequest = (body: CareRequestCreate) =>
  call<CareRequestRead>("/care-requests", { method: "POST", body, mock: () => mock.createCareRequest(body) });
export const getBookingOptions = (request_id: number) =>
  call<BookingOptionList>(`/care-requests/${request_id}/options`, { mock: () => mock.getBookingOptions(request_id) });
export const bookAppointment = (body: AppointmentCreate) =>
  call<AppointmentRead>("/appointments", { method: "POST", body, mock: () => mock.bookAppointment(body) });
export const getNeighborhood = (entity_type: GraphEntityType, entity_id: number, depth = 2) =>
  call<GraphNeighborhood>("/graph/neighborhoods", {
    query: { entity_type, entity_id, depth, max_nodes: 50 },
    mock: () => mock.getNeighborhood(entity_type, entity_id),
  });

// ---------- Remote diagnosis (RD) ----------
// Every read of this endpoint is written to access_log by the backend (RD-009).
export const getDiagnosisTimeline = (patient_id: number, filters: { modality?: Modality; status?: DiagnosisStatus } = {}) =>
  call<DiagnosisTimeline>(`/patients/${patient_id}/diagnoses`, {
    query: filters,
    mock: () => mock.getDiagnosisTimeline(patient_id, filters),
  });
export const getDiagnosis = (diagnosis_id: number) =>
  call<DiagnosisRead>(`/diagnoses/${diagnosis_id}`, { mock: () => mock.getDiagnosis(diagnosis_id) });
export const listStatusChanges = (diagnosis_id: number) =>
  call<StatusChangeRead[]>(`/diagnoses/${diagnosis_id}/status-changes`, { mock: () => mock.listStatusChanges(diagnosis_id) });
export const changeDiagnosisStatus = (diagnosis_id: number, new_status: DiagnosisStatus, notes?: string) =>
  call<StatusChangeRead>(`/diagnoses/${diagnosis_id}/status-changes`, {
    method: "POST",
    body: { new_status, notes: notes || null },
    mock: () => mock.changeDiagnosisStatus(diagnosis_id, new_status, notes),
  });
export const signDiagnosis = (diagnosis_id: number) =>
  call<SignatureRead>(`/diagnoses/${diagnosis_id}/signatures`, {
    method: "POST",
    // Demo signature: a real system signs the record hash with the doctor's key.
    body: { signature_type: "doctor", signature: `demo-signature-${Date.now()}` },
    mock: () => mock.signDiagnosis(diagnosis_id),
  });
export const listAccessLogs = (q: { diagnosis_id?: number; evidence_id?: number }) =>
  call<Page<AccessLogRead>>("/access-logs", { query: q, mock: () => mock.listAccessLogs(q) });
export const checkIntegrity = (evidence_id: number) =>
  call<IntegrityCheckRead>(`/evidence-files/${evidence_id}/integrity-checks`, { method: "POST", mock: () => mock.checkIntegrity(evidence_id) });

/** Download an evidence file (the backend logs the access). Returns null in mock mode. */
export async function openEvidence(evidence_id: number): Promise<Blob | null> {
  if (USE_MOCK) return null;
  const token = currentToken();
  const res = await fetch(`/api/evidence-files/${evidence_id}/content`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new ApiError(res.status, undefined, `Could not open file (HTTP ${res.status}).`);
  return res.blob();
}
export const createDiagnosis = (body: DiagnosisCreate) =>
  call<DiagnosisRead>("/diagnoses", { method: "POST", body, mock: () => mock.createDiagnosis(body) });

// ---------- Records compliance (DM) ----------
export const listExpiringRecords = (within_days = 30, record_type?: "diagnosis" | "evidence") =>
  call<ExpiringRecord[]>("/expiring-records", { query: { within_days, record_type }, mock: () => mock.listExpiringRecords(within_days, record_type) });
export const listDestructionLogs = () =>
  call<Page<DestructionLogRead>>("/destruction-logs", { query: { limit: 50 }, mock: mock.listDestructionLogs });
export const requestDestruction = (record_type: "diagnosis" | "evidence", record_id: number) =>
  call<DestructionRequestRead>("/destruction-requests", {
    method: "POST",
    body: { record_type, record_id },
    mock: () => mock.requestDestruction(record_type, record_id),
  });
export const decideDestruction = (request_id: number, status: "approved" | "rejected") =>
  call<DestructionRequestRead>(`/destruction-requests/${request_id}`, {
    method: "PATCH",
    body: { status },
    mock: () => mock.decideDestruction(request_id, status),
  });

// ---------- Login accounts (SY-002, admin) ----------
export const listUsers = (role?: Role) => call<Page<UserRead>>("/users", { query: { role, limit: 500 }, mock: () => mock.listUsers(role) });
/** Password goes to the backend only (hashed there); never stored in the frontend. */
export const createUser = (body: UserCreate) => call<UserRead>("/users", { method: "POST", body, mock: () => mock.createUser(body) });
/** New staff (ADM-002): the person first, then their login with createUser. */
export const createDoctor = (body: DoctorCreate) => call<DoctorRead>("/doctors", { method: "POST", body, mock: () => mock.createDoctor(body) });
export const createCrewMember = (body: CrewMemberCreate) => call<CrewMemberRead>("/crew-members", { method: "POST", body, mock: () => mock.createCrewMember(body) });

// ---------- Appointments ----------
export const listAppointments = (q: { date?: string; doctor_id?: number; patient_id?: number; patrol_car_id?: number; modality?: Modality; limit?: number; hide_cancelled?: boolean }) =>
  call<Page<AppointmentRead>>("/appointments", { query: q, mock: () => mock.listAppointments(q) });
/** Cancel ({status: "cancelled"}) or reschedule ({slot_id, doctor_id, patrol_car_id} from an alternative). Reschedule returns the new appointment. */
export const updateAppointment = (appointment_id: number, body: AppointmentUpdate) =>
  call<AppointmentRead>(`/appointments/${appointment_id}`, { method: "PATCH", body, mock: () => mock.updateAppointment(appointment_id, body) });

// ---------- Consent (RD-006, DM-007) ----------
export const getConsentStatus = (patient_id: number, consent_type: ConsentType, appointment_id?: number) =>
  call<ConsentStatus>(`/patients/${patient_id}/consent-status`, {
    query: { consent_type, appointment_id },
    mock: () => mock.getConsentStatus(patient_id, consent_type, appointment_id),
  });
export const giveConsent = (patient_id: number, body: ConsentCreate) =>
  call<ConsentRead>(`/patients/${patient_id}/consents`, { method: "POST", body, mock: () => mock.giveConsent(patient_id, body) });

// ---------- Evidence upload (RD-003) ----------
export async function uploadDiagnosisEvidence(diagnosis_id: number, file: File, file_type: EvidenceFileType, captured_at: string): Promise<EvidenceFileRead> {
  if (USE_MOCK) return mock.uploadDiagnosisEvidence(diagnosis_id, file, file_type, captured_at);
  const form = new FormData();
  form.set("file", file);
  form.set("file_type", file_type);
  form.set("captured_at", captured_at);
  const token = currentToken();
  const res = await fetch(`/api/diagnoses/${diagnosis_id}/evidence-files`, {
    method: "POST",
    body: form, // the browser sets the multipart Content-Type itself
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) {
    const p = await res.json().catch(() => ({}));
    throw new ApiError(res.status, p.code, p.detail ?? `HTTP ${res.status}`);
  }
  return res.json();
}

// ---------- Patient registration + privacy notice (PAT-001, DM-008) ----------
export const listPrivacyNotices = () => call<PrivacyNoticeRead[]>("/privacy-notices", { mock: mock.listPrivacyNotices });
export const createPatient = (body: PatientCreate) => {
  patientCache = null;
  return call<PatientRead>("/patients", { method: "POST", body, mock: () => mock.createPatient(body) });
};
export const acknowledgeNotice = (patient_id: number, notice_version: number) =>
  call<NoticeAckRead>(`/patients/${patient_id}/notice-acknowledgements`, { method: "POST", body: { notice_version }, mock: () => mock.acknowledgeNotice(patient_id, notice_version) });

// ---------- Consents (RD-006) ----------
export const listConsents = (patient_id: number) =>
  call<ConsentRead[]>(`/patients/${patient_id}/consents`, { mock: () => mock.listConsents(patient_id) });
export const withdrawConsent = (patient_id: number, consent_id: number) =>
  call<ConsentRead>(`/patients/${patient_id}/consents/${consent_id}/withdrawal`, { method: "POST", mock: () => mock.withdrawConsent(patient_id, consent_id) });

// ---------- Patient symptom uploads (RD-008) ----------
export const listAppointmentEvidence = (appointment_id: number) =>
  call<EvidenceFileRead[]>(`/appointments/${appointment_id}/evidence-files`, { mock: () => mock.listAppointmentEvidence(appointment_id) });
export async function uploadAppointmentEvidence(appointment_id: number, file: File, file_type: EvidenceFileType, captured_at: string): Promise<EvidenceFileRead> {
  if (USE_MOCK) return mock.uploadAppointmentEvidence(appointment_id, file, file_type, captured_at);
  const form = new FormData();
  form.set("file", file);
  form.set("file_type", file_type);
  form.set("captured_at", captured_at);
  const token = currentToken();
  const res = await fetch(`/api/appointments/${appointment_id}/evidence-files`, { method: "POST", body: form, headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) {
    const p = await res.json().catch(() => ({}));
    throw new ApiError(res.status, p.code, p.detail ?? `HTTP ${res.status}`);
  }
  return res.json();
}

// ---------- Crew (SD-005, ADM-001) ----------
/** The signed-in crew member's visits: address, car and times only (SY-002). */
export const listMyCrewVisits = (date: string) =>
  call<Page<CrewAppointmentRead>>("/appointments", { query: { date }, mock: () => mock.listMyCrewVisits(date) });
export const getTravelEstimate = (patrol_car_id: number, location_id: number) =>
  call<TravelEstimate>("/travel-estimates", { query: { patrol_car_id, location_id }, mock: () => mock.getTravelEstimate(patrol_car_id, location_id) });

// ---------- Administration (ADM-001, ADM-002) ----------
export const listDayVisits = (date: string, area_id?: number) =>
  call<Page<AppointmentRead>>("/appointments", { query: { date, area_id, limit: 200 }, mock: () => mock.listDayVisits(date, area_id) });
export const listCrewAssignments = (date: string) =>
  call<Page<CrewAssignmentRead>>("/crew-assignments", { query: { date, limit: 200 }, mock: () => setup.listShifts(date) });
export const listCrewMembers = () => call<Page<CrewMemberRead>>("/crew-members", { query: { limit: 200 }, mock: mock.listCrewMembers });
export const listPatrolCars = () => call<Page<PatrolCarRead>>("/patrol-cars", { query: { limit: 200 }, mock: mock.listPatrolCars });
export const listDoctors = () => call<Page<DoctorRead>>("/doctors", { query: { limit: 200 }, mock: mock.listDoctors });

// ---------- Graph sync + backups (GFR-004..006, DM-009) ----------
export const getSyncStatus = () => call<SyncStatusSummary>("/graph/sync-status", { mock: mock.getSyncStatus });
export const listSyncEvents = (status?: "pending" | "done" | "failed") =>
  call<Page<SyncEventRead>>("/graph/sync-events", { query: { status, limit: 50 }, mock: () => mock.listSyncEvents(status) });
export const runReconciliation = (requeue: boolean) =>
  call<ReconciliationReport>("/graph/reconciliations", { method: "POST", body: { requeue }, mock: () => mock.runReconciliation(requeue) });
export const listBackups = () => call<Page<BackupRead>>("/backups", { query: { limit: 20 }, mock: mock.listBackups });
export const startBackup = () => call<BackupRead>("/backups", { method: "POST", mock: mock.startBackup });

// ---------- Real-time (RT-005..RT-013, GFR-013, SY-001) ----------
// Emergencies: admin enters phone calls, doctors raise their own. Patients call the hospital (no form).
export const listAlerts = (q: { status?: AlertStatus; urgency_level?: UrgencyLevel } = {}) =>
  call<Page<EmergencyAlertRead>>("/emergency-alerts", { query: { ...q, limit: 50 }, mock: () => rt.listAlerts(q) });
export const createAlert = (body: EmergencyAlertCreate) =>
  call<EmergencyAlertRead>("/emergency-alerts", { method: "POST", body, mock: () => rt.createAlert(body) });
export const updateAlert = (alert_id: number, body: { status?: "resolved" | "cancelled"; urgency_level?: UrgencyLevel }) =>
  call<EmergencyAlertRead>(`/emergency-alerts/${alert_id}`, { method: "PATCH", body, mock: () => rt.updateAlert(alert_id, body) });
export const proposeDispatches = (alert_id: number, max_candidates = 3) =>
  call<DispatchRead[]>(`/emergency-alerts/${alert_id}/dispatches`, { method: "POST", body: { max_candidates }, mock: () => rt.proposeDispatches(alert_id, max_candidates) });
export const listDispatches = (alert_id: number) =>
  call<DispatchRead[]>(`/emergency-alerts/${alert_id}/dispatches`, { mock: () => rt.listDispatches(alert_id) });
/** Admin: confirmed / rejected. Crew: acknowledged / completed. */
export const updateDispatch = (dispatch_id: number, status: "confirmed" | "rejected" | "acknowledged" | "completed") =>
  call<DispatchUpdateRead>(`/dispatches/${dispatch_id}`, { method: "PATCH", body: { status }, mock: () => rt.updateDispatch(dispatch_id, status) });
export const getCrewDispatch = (dispatch_id: number) =>
  call<CrewDispatchRead>(`/dispatches/${dispatch_id}`, { mock: () => rt.getCrewDispatch(dispatch_id) });
export const listUrgentDoctors = (alert_id: number, patrol_car_id?: number, duration_minutes = 60) =>
  call<UrgentDoctorCandidateList>(`/emergency-alerts/${alert_id}/doctor-candidates`, {
    query: { patrol_car_id, duration_minutes }, mock: () => rt.listUrgentDoctors(alert_id, { patrol_car_id, duration_minutes }),
  });
export const assignUrgentDoctor = (alert_id: number, body: DoctorAssignmentCreate) =>
  call<DoctorAssignmentRead>(`/emergency-alerts/${alert_id}/doctor-assignment`, { method: "POST", body, mock: () => rt.assignUrgentDoctor(alert_id, body) });

// Doctor or car unavailable (RT-008, RT-009) and moving visits to another car (RT-010)
export const markUnavailable = (body: ResourceUnavailabilityCreate) =>
  call<ResourceUnavailabilityCreated>("/resource-unavailabilities", { method: "POST", body, mock: () => rt.markUnavailable(body) });
export const listUnavailabilities = (q: { resource_type?: ResourceType; resource_id?: number } = {}) =>
  call<Page<ResourceUnavailabilityRead>>("/resource-unavailabilities", { query: { ...q, limit: 500 }, mock: () => rt.listUnavailabilities(q) });
export const cancelUnavailability = (unavailability_id: number) =>
  call<void>(`/resource-unavailabilities/${unavailability_id}`, { method: "DELETE", mock: () => rt.cancelUnavailability(unavailability_id) });
export const listReassignmentProposals = (q: { patrol_car_id?: number; route_id?: number }) =>
  call<ReassignmentProposal[]>("/reassignment-proposals", { query: q, mock: () => rt.listReassignmentProposals(q) });
export const reassignVisit = (appointment_id: number, to_patrol_car_id: number) =>
  call<ReassignmentRead>("/reassignments", { method: "POST", body: { appointment_id, to_patrol_car_id }, mock: () => rt.reassignVisit(appointment_id, to_patrol_car_id) });
export const listDoctorSlots = (doctor_id: number, starts_from: string, starts_before: string) =>
  call<SlotRead[]>(`/doctors/${doctor_id}/slots`, { query: { starts_from, starts_before, free_only: false }, mock: () => rt.listDoctorSlots(doctor_id, { starts_from, starts_before }) });

// Notifications (RT-011, RT-012) and the plan change log (SY-001)
export const listNotifications = (unread_only = false) =>
  call<Page<NotificationRead>>("/notifications", { query: { unread_only, limit: 50 }, mock: () => rt.listNotifications(unread_only) });
export const updateNotification = (notification_id: number, body: NotificationUpdate) =>
  call<NotificationRead>(`/notifications/${notification_id}`, { method: "PATCH", body, mock: () => rt.updateNotification(notification_id, body) });
export const getAppointmentAlternatives = (appointment_id: number) =>
  call<BookingOptionList>(`/appointments/${appointment_id}/alternatives`, { mock: () => rt.getAppointmentAlternatives(appointment_id) });
export const listPlanChanges = (q: { trigger_type?: PlanTrigger; changed_from?: string; changed_before?: string } = {}) =>
  call<Page<PlanChangeRead>>("/plan-changes", { query: { ...q, limit: 100 }, mock: () => rt.listPlanChanges(q) });

// ---------- Patient's own details (PAT-001) ----------
export const getPatient = (patient_id: number) => call<PatientRead>(`/patients/${patient_id}`, { mock: () => setup.getPatient(patient_id) });
export const updatePatient = (patient_id: number, body: PatientUpdate) =>
  call<PatientRead>(`/patients/${patient_id}`, { method: "PATCH", body, mock: () => setup.updatePatient(patient_id, body) });
/** A new primary location ends the previous one (kept as history). */
export const addPatientLocation = (patient_id: number, body: PatientLocationCreate) => {
  patientCache = null;
  return call<PatientLocationRead>(`/patients/${patient_id}/locations`, { method: "POST", body, mock: () => setup.addPatientLocation(patient_id, body) });
};

// ---------- Setup forms (ADM-002, SD-001) ----------
export const listAvailabilities = (doctor_id: number) =>
  call<DoctorAvailabilityRead[]>(`/doctors/${doctor_id}/availabilities`, { mock: () => setup.listAvailabilities(doctor_id) });
export const addAvailability = (doctor_id: number, body: DoctorAvailabilityCreate) =>
  call<DoctorAvailabilityRead>(`/doctors/${doctor_id}/availabilities`, { method: "POST", body, mock: () => setup.addAvailability(doctor_id, body) });
export const deleteAvailability = (doctor_id: number, availability_id: number) =>
  call<void>(`/doctors/${doctor_id}/availabilities/${availability_id}`, { method: "DELETE", mock: () => setup.deleteAvailability(doctor_id, availability_id) });
export const createPatrolCar = (body: PatrolCarCreate) => call<PatrolCarRead>("/patrol-cars", { method: "POST", body, mock: () => setup.createPatrolCar(body) });
export const listPatrolSchedules = (q: { patrol_car_id?: number } = {}) =>
  call<Page<PatrolScheduleRead>>("/patrol-schedules", { query: { ...q, limit: 200 }, mock: () => setup.listPatrolSchedules(q) });
export const createPatrolSchedule = (body: PatrolScheduleCreate) =>
  call<PatrolScheduleRead>("/patrol-schedules", { method: "POST", body, mock: () => setup.createPatrolSchedule(body) });
export const deletePatrolSchedule = (id: number) => call<void>(`/patrol-schedules/${id}`, { method: "DELETE", mock: () => setup.deletePatrolSchedule(id) });
export const listEquipment = () => call<Page<EquipmentRead>>("/equipment", { query: { limit: 200 }, mock: setup.listEquipment });
export const listCarEquipment = (car: number) => call<CarEquipmentRead[]>(`/patrol-cars/${car}/equipment`, { mock: () => setup.listCarEquipment(car) });
export const addCarEquipment = (car: number, body: CarEquipmentCreate) =>
  call<CarEquipmentRead>(`/patrol-cars/${car}/equipment`, { method: "POST", body, mock: () => setup.addCarEquipment(car, body) });
export const removeCarEquipment = (car: number, id: number) =>
  call<void>(`/patrol-cars/${car}/equipment/${id}`, { method: "DELETE", mock: () => setup.removeCarEquipment(car, id) });
/** Overlapping shifts for one crew member return 409 `shift_overlap`. */
export const createShift = (body: CrewAssignmentCreate) => call<CrewAssignmentRead>("/crew-assignments", { method: "POST", body, mock: () => setup.createShift(body) });
export const deleteShift = (id: number) => call<void>(`/crew-assignments/${id}`, { method: "DELETE", mock: () => setup.deleteShift(id) });

// ---------- Unsigned records (DM-005) and road reports (RT-002) ----------
export const listUnsigned = (q: { overdue_only?: boolean; doctor_id?: number } = {}) =>
  call<UnsignedDiagnosis[]>("/unsigned-diagnoses", { query: q, mock: () => setup.listUnsigned(q) });
/** Crew or admin: a road is blocked or slow. The backend re-plans routes on it in the background (RT-003). */
export const reportTrafficEvent = (body: TrafficEventCreate) =>
  call<TrafficEventRead>("/traffic-events", { method: "POST", body, mock: () => setup.reportTrafficEvent(body) });
