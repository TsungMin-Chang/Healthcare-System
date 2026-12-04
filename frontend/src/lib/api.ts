// One function per backend endpoint. While the backend still returns 501,
// NEXT_PUBLIC_USE_MOCK=true (the default) returns mock data from src/mocks.
// Set NEXT_PUBLIC_USE_MOCK=false in .env.local to call the real FastAPI backend
// (Next.js forwards /api/* to http://localhost:8000, see next.config.ts).
import * as mock from "@/mocks/handlers";
import type {
  AppointmentCreate, AppointmentRead, AreaRead, BookingOptionList, CareRequestCreate, CareRequestRead,
  CoverageGapReport, CoverageResult, DestructionRequestRead, DiagnosisCreate, DiagnosisRead, DiagnosisTimeline,
  ExpiringRecord, GraphEntityType, GraphNeighborhood, Page, PatientRead, PatrolCarPositionCollection, Role,
  RouteRead, RouteSummary, StatusChangeRead, SignatureRead, AccessLogRead, IntegrityCheckRead, Modality, DiagnosisStatus,
  ConsentStatus, ConsentType, ConsentCreate, ConsentRead, EvidenceFileRead, EvidenceFileType, DestructionLogRead,
} from "./types";

export const USE_MOCK = process.env.NEXT_PUBLIC_USE_MOCK !== "false";

/** Error in the backend's RFC 9457 "problem details" format. */
export class ApiError extends Error {
  constructor(public status: number, public code: string | undefined, detail: string) {
    super(detail);
  }
}

// Dev tokens per role, printed by: docker compose exec backend python scripts/dev_token.py --role admin
// (NEXT_PUBLIC_ variables must be written out literally so Next.js can inline them.)
const TOKENS: Record<Role, string | undefined> = {
  admin: process.env.NEXT_PUBLIC_TOKEN_ADMIN,
  doctor: process.env.NEXT_PUBLIC_TOKEN_DOCTOR,
  patient: process.env.NEXT_PUBLIC_TOKEN_PATIENT,
  crew: process.env.NEXT_PUBLIC_TOKEN_CREW,
  custodian: process.env.NEXT_PUBLIC_TOKEN_CUSTODIAN,
};

function currentRole(): Role {
  if (typeof window === "undefined") return "admin";
  return (localStorage.getItem("role") as Role) ?? "admin";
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
  const token = TOKENS[currentRole()];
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
    throw new ApiError(res.status, p.code, p.detail ?? p.title ?? `HTTP ${res.status}`);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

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
  const token = TOKENS[currentRole()];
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
export const listAppointments = (q: { date?: string; doctor_id?: number; patient_id?: number; modality?: Modality }) =>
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
  const token = TOKENS[currentRole()];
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
