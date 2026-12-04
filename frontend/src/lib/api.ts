// One function per backend endpoint. While the backend still returns 501,
// NEXT_PUBLIC_USE_MOCK=true (the default) returns mock data from src/mocks.
// Set NEXT_PUBLIC_USE_MOCK=false in .env.local to call the real FastAPI backend
// (Next.js forwards /api/* to http://localhost:8000, see next.config.ts).
import * as mock from "@/mocks/handlers";
import type {
  AppointmentCreate, AppointmentRead, AreaRead, BookingOptionList, CareRequestCreate, CareRequestRead,
  CoverageGapReport, CoverageResult, DestructionRequestRead, DiagnosisCreate, DiagnosisRead, DiagnosisTimeline,
  ExpiringRecord, GraphEntityType, GraphNeighborhood, Page, PatientRead, PatrolCarPositionCollection, Role,
  RouteRead, RouteSummary,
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
export const getDiagnosisTimeline = (patient_id: number) =>
  call<DiagnosisTimeline>(`/patients/${patient_id}/diagnoses`, { mock: () => mock.getDiagnosisTimeline(patient_id) });
export const createDiagnosis = (body: DiagnosisCreate) =>
  call<DiagnosisRead>("/diagnoses", { method: "POST", body, mock: () => mock.createDiagnosis(body) });

// ---------- Records compliance (DM) ----------
export const listExpiringRecords = (within_days = 30) =>
  call<ExpiringRecord[]>("/expiring-records", { query: { within_days }, mock: mock.listExpiringRecords });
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
