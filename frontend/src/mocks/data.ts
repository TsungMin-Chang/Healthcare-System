// Synthetic demo data around Hsinchu (no real people). Shapes follow docs/openapi.json.
// Demo day: tomorrow with mock data; today with the real backend (see DEMO_DATE).
import type { AreaRead, LocationRead, PatientRead, DoctorRead, PatrolCarStatus, RouteRead } from "@/lib/types";

// Demo day = tomorrow (Taipei time), so mock dates always fall inside the 14-day booking window.
const taipeiToday = () => new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Taipei" }));
export const ymd = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const addDays = (d: Date, n: number) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
export const TODAY = ymd(taipeiToday());
// Mock routes and visits are invented for tomorrow; real data lives on real days, so start from today.
export const DEMO_DATE = process.env.NEXT_PUBLIC_USE_MOCK === "false" ? TODAY : ymd(addDays(taipeiToday(), 1));
/** Last day patients may book (PAT-002: the next 14 days). */
export const BOOKING_HORIZON_END = ymd(addDays(taipeiToday(), 14));
const T = "2026-12-01T09:00:00+08:00"; // generic updated_at

const box = (w: number, s: number, e: number, n: number): AreaRead["geometry"] => ({
  type: "MultiPolygon",
  coordinates: [[[[w, s], [e, s], [e, n], [w, n], [w, s]]]],
});

export const areas: AreaRead[] = [
  { area_id: 1, area_name: "East District (NTHU)", area_type: "patrol", required_from: "08:00:00", required_to: "18:00:00", geometry: box(120.962, 24.778, 121.004, 24.806), updated_at: T },
  { area_id: 2, area_name: "North District", area_type: "patrol", required_from: "08:00:00", required_to: "18:00:00", geometry: box(120.948, 24.806, 120.998, 24.836), updated_at: T },
  { area_id: 3, area_name: "Zhubei", area_type: "patrol", required_from: "08:00:00", required_to: "18:00:00", geometry: box(120.998, 24.806, 121.036, 24.836), updated_at: T },
];

const loc = (location_id: number, lon: number, lat: number, address: string, location_type: LocationRead["location_type"] = "home"): LocationRead => ({
  location_id, address, location_type, geometry: { type: "Point", coordinates: [lon, lat] }, updated_at: T,
});

export const locations: LocationRead[] = [
  loc(1, 120.990, 24.795, "No. 12, Guangfu Rd. Sec. 2, East Dist."),
  loc(2, 120.975, 24.788, "No. 88, Jianxin Rd., East Dist."),
  loc(3, 120.970, 24.820, "No. 5, Beida Rd., North Dist."),
  loc(4, 120.985, 24.826, "No. 31, Zhonghua Rd. Sec. 2, North Dist."),
  loc(5, 121.015, 24.820, "No. 66, Guangming 6th Rd., Zhubei"),
  loc(6, 120.998, 24.783, "No. 9, Gaofeng Rd., East Dist."),
  loc(7, 120.984, 24.782, "No. 3, Daxue Rd., East Dist."),
  loc(10, 120.968, 24.801, "Clinic depot, East Dist.", "depot"),
];
export const locById = (id: number) => locations.find((l) => l.location_id === id)!;

const patient = (id: number, full_name: string, birth_date: string, location_id: number, guardian?: string): PatientRead => ({
  patient_id: id, full_name, birth_date, phone: "0900-000-00" + id, email: null,
  emergency_contact_name: null, emergency_contact_phone: null,
  guardian_name: guardian ?? null, guardian_phone: guardian ? "0911-000-000" : null,
  has_national_id: true, identity_verified_at: "2026-11-01T10:00:00+08:00",
  primary_location: { patient_location_id: id, patient_id: id, location: locById(location_id), label: "Home", is_primary: true, valid_from: "2026-01-01T00:00:00+08:00", valid_to: null },
  updated_at: T,
});

export const patients: PatientRead[] = [
  patient(1, "Lin Mei-hua", "1941-03-12", 1),
  patient(2, "Chen Wen-li", "1955-07-30", 2),
  patient(3, "Wang Yu-ting", "2012-05-02", 3, "Wang Da-wei"), // minor: retention = age 18 + 7 years
  patient(4, "Chang Kuo-hsiung", "1948-11-19", 4),
  patient(5, "Li Shu-fen", "1960-02-14", 5),
  patient(6, "Huang Chih-ming", "1952-09-08", 6),
];

export const doctors: Pick<DoctorRead, "doctor_id" | "full_name" | "specialty_code" | "clinic_id" | "practice_area_id">[] = [
  { doctor_id: 1, full_name: "Dr. Wang Chia-hao", specialty_code: "GEN", clinic_id: 1, practice_area_id: 1 },
  { doctor_id: 2, full_name: "Dr. Hsu Ya-ting", specialty_code: "CARD", clinic_id: 1, practice_area_id: 1 },
  { doctor_id: 3, full_name: "Dr. Lee Po-wen", specialty_code: "GEN", clinic_id: 1, practice_area_id: 2 },
];
export const doctorBrief = (id: number) => {
  const d = doctors.find((x) => x.doctor_id === id)!;
  return { doctor_id: d.doctor_id, full_name: d.full_name, specialty_code: d.specialty_code };
};

export const cars: { patrol_car_id: number; plate_number: string; status: PatrolCarStatus; lon: number; lat: number; active_route_id: number | null }[] = [
  { patrol_car_id: 1, plate_number: "HC-1201", status: "en_route", lon: 120.981, lat: 24.791, active_route_id: 1 },
  { patrol_car_id: 2, plate_number: "HC-1202", status: "idle", lon: 120.968, lat: 24.801, active_route_id: null },
  { patrol_car_id: 3, plate_number: "HC-1203", status: "on_visit", lon: 121.015, lat: 24.820, active_route_id: null },
  { patrol_car_id: 4, plate_number: "HC-1204", status: "unavailable", lon: 120.958, lat: 24.815, active_route_id: null },
];
export const carBrief = (id: number) => {
  const c = cars.find((x) => x.patrol_car_id === id)!;
  return { patrol_car_id: c.patrol_car_id, plate_number: c.plate_number, status: c.status };
};

// Which car covers which area, and when (patrol_schedule).
export const schedules = [
  { patrol_schedule_id: 1, patrol_car_id: 1, area_id: 1, start_time: "08:00:00", end_time: "18:00:00" },
  { patrol_schedule_id: 2, patrol_car_id: 2, area_id: 1, start_time: "13:00:00", end_time: "18:00:00" },
  { patrol_schedule_id: 3, patrol_car_id: 2, area_id: 2, start_time: "08:00:00", end_time: "12:00:00" },
  { patrol_schedule_id: 4, patrol_car_id: 3, area_id: 3, start_time: "08:00:00", end_time: "18:00:00" },
];

const at = (hhmm: string) => `${DEMO_DATE}T${hhmm}:00+08:00`;
const pt = (lon: number, lat: number) => ({ type: "Point" as const, coordinates: [lon, lat] as [number, number] });

// Car 1's home visits tomorrow, planned in two blocks (SD-003 v3):
// morning = visits booked before 12:00, afternoon = the rest, each block in shortest-road order.
// The car reaches the first visit of a block at its booked time, then drives on without waiting.
export const carOneVisits = [
  { appointment_id: 102, patient_id: 2, location_id: 2, booked: "09:00" },
  { appointment_id: 101, patient_id: 1, location_id: 1, booked: "10:00" },
  { appointment_id: 106, patient_id: 6, location_id: 6, booked: "14:00" },
  { appointment_id: 107, patient_id: 6, location_id: 7, booked: "15:00" },
];

export const routes: RouteRead[] = [
  {
    route_id: 1, patrol_car_id: 1, route_date: DEMO_DATE, version: 1, is_active: true, reason: "planned",
    supersedes_route_id: null, distance_km: 9.8, est_minutes: 41, computed_at: at("07:30"),
    geometry: {
      type: "LineString",
      coordinates: [[120.968, 24.801], [120.971, 24.794], [120.975, 24.788], [120.982, 24.791], [120.990, 24.795], [120.995, 24.789], [120.998, 24.783], [120.991, 24.782], [120.984, 24.782]],
    },
    stops: [
      // morning: on time, then traffic on Guangfu Rd. makes stop 2 six minutes late
      { route_stop_id: 11, stop_seq: 1, location_id: 2, point: pt(120.975, 24.788), appointment_id: 102, alert_id: null, eta: at("09:00"), delay_minutes: 0, arrived_at: null, reachable: true },
      { route_stop_id: 12, stop_seq: 2, location_id: 1, point: pt(120.990, 24.795), appointment_id: 101, alert_id: null, eta: at("10:06"), delay_minutes: 6, arrived_at: null, reachable: true },
      // afternoon: starts at the first afternoon booking, the next visit follows without waiting
      { route_stop_id: 13, stop_seq: 3, location_id: 6, point: pt(120.998, 24.783), appointment_id: 106, alert_id: null, eta: at("14:00"), delay_minutes: 0, arrived_at: null, reachable: true },
      { route_stop_id: 14, stop_seq: 4, location_id: 7, point: pt(120.984, 24.782), appointment_id: 107, alert_id: null, eta: at("14:42"), delay_minutes: 0, arrived_at: null, reachable: true },
    ],
    unreachable: [],
  },
];

/** Roads reported blocked or slow in this session (RT-002); shown by the traffic-impacts mock. */
export const roadReports: { id: number; coords: number[][]; blocked: boolean; type: string; ends_at: string | null }[] = [];
