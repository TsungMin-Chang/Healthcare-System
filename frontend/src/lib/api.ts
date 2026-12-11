// One function per backend endpoint. While the backend still returns 501,
// NEXT_PUBLIC_USE_MOCK=true (the default) returns mock data from src/mocks.
// Set NEXT_PUBLIC_USE_MOCK=false in .env.local to call the real FastAPI backend
// (Next.js forwards /api/* to http://localhost:8000, see next.config.ts).
import * as mock from "@/mocks/handlers";
import { readSession, type Session } from "./session";
import type {
  AppointmentCreate, AppointmentRead, AreaRead, BookingOptionList, CareRequestCreate, CareRequestRead,
  CoverageGapReport, CoverageResult, DestructionRequestRead, DiagnosisCreate, DiagnosisRead, DiagnosisTimeline,
  ExpiringRecord, GraphEntityType, GraphNeighborhood, Page, PatientRead, PatrolCarPositionCollection, Role,
  RouteRead, RouteSummary, StatusChangeRead, SignatureRead, AccessLogRead, IntegrityCheckRead, Modality, DiagnosisStatus,
  ConsentStatus, ConsentType, ConsentCreate, ConsentRead, EvidenceFileRead, EvidenceFileType, DestructionLogRead, TrafficImpactCollection, TrafficFeedStatus,
  PatientCreate, PrivacyNoticeRead, NoticeAckRead, CrewAppointmentRead, CrewAssignmentRead, CrewMemberRead, PatrolCarRead, DoctorRead,
  SyncStatusSummary, SyncEventRead, ReconciliationReport, BackupRead, TravelEstimate,
} from "./types";

export const USE_MOCK = process.env.NEXT_PUBLIC_USE_MOCK !== "false";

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
    throw new ApiError(res.status, p.code, p.detail ?? p.title ?? `HTTP ${res.status}`);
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
export const getRoute = (route_id: number) =>
  call<RouteRead>(`/routes/${route_id}`, { mock: () => mock.getRoute(route_id) });
export const getCoverageGaps = (date: string) =>
  call<CoverageGapReport>("/coverage-gaps", { query: { date }, mock: () => mock.getCoverageGaps(date) });

export const getTrafficImpacts = () => call<TrafficImpactCollection>("/traffic-impacts", { mock: mock.getTrafficImpacts });
export const getTrafficFeedStatus = () => call<TrafficFeedStatus>("/traffic-feed/status", { mock: mock.getTrafficFeedStatus });

// ---------- Patients ----------
export const listPatients = () => call<Page<PatientRead>>("/patients", { query: { limit: 100 }, mock: mock.listPatients });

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

// ---------- Appointments ----------
export const listAppointments = (q: { date?: string; doctor_id?: number; patient_id?: number; patrol_car_id?: number; modality?: Modality }) =>
  call<Page<AppointmentRead>>("/appointments", { query: q, mock: () => mock.listAppointments(q) });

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
export const createPatient = (body: PatientCreate) =>
  call<PatientRead>("/patients", { method: "POST", body, mock: () => mock.createPatient(body) });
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
export const listDayVisits = (date: string) =>
  call<Page<AppointmentRead>>("/appointments", { query: { date, limit: 200 }, mock: () => mock.listDayVisits(date) });
export const listCrewAssignments = (date: string) =>
  call<Page<CrewAssignmentRead>>("/crew-assignments", { query: { date, limit: 200 }, mock: mock.listCrewAssignments });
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
