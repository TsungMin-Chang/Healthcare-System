"use client";
// Admin live map: SD-002 (coverage query), SD-003/SD-004 (route), SD-006 (coverage gaps), RT-013 (car positions).
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { MapView } from "@/components/map";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import type { AreaRead, CoverageGapReport, CoverageResult, PatientRead, PatrolCarPositionCollection, RouteRead } from "@/lib/types";
import { DEMO_DATE } from "@/mocks/data";

const time = (iso: string | null | undefined) => (iso ? iso.slice(11, 16) : "–");

export default function AdminMapPage() {
  const [areas, setAreas] = useState<AreaRead[]>([]);
  const [cars, setCars] = useState<PatrolCarPositionCollection>();
  const [patients, setPatients] = useState<PatientRead[]>([]);

  const [patientId, setPatientId] = useState(1);
  const [at, setAt] = useState("10:00");
  const [coverage, setCoverage] = useState<CoverageResult | null>(null);

  const [route, setRoute] = useState<RouteRead | null>(null);
  const [gaps, setGaps] = useState<CoverageGapReport | null>(null);

  useEffect(() => {
    api.listAreas().then((p) => setAreas(p.items));
    api.getCarPositions().then(setCars);
    api.listPatients().then((p) => setPatients(p.items));
  }, []);

  const runCoverage = async () => {
    try {
      setCoverage(await api.getCoverage({ patient_id: patientId, at: `${DEMO_DATE}T${at}:00+08:00` }));
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const showRoute = async (patrol_car_id: number) => {
    const list = await api.listRoutes({ patrol_car_id, route_date: DEMO_DATE, active_only: true });
    if (!list.items.length) return toast.info("This car has no active route today.");
    setRoute(await api.getRoute(list.items[0].route_id));
  };

  const points = patients.map((p) => {
    const [lon, lat] = p.primary_location!.location.geometry.coordinates as number[];
    return { id: `p${p.patient_id}`, lon, lat, label: `Patient #${p.patient_id} ${p.full_name}`, color: p.patient_id === patientId ? "#be185d" : "#f472b6" };
  });

  return (
    <div className="grid grid-cols-[340px_1fr] gap-6">
      <div className="space-y-6">
        <h1 className="text-2xl font-semibold">Live map</h1>
        <p className="text-sm text-muted-foreground">Demo day {DEMO_DATE}</p>

        {/* SD-002 */}
        <section className="space-y-3 rounded-lg border p-4">
          <h2 className="font-medium">Which car covers this patient?</h2>
          <select className="w-full rounded-md border px-2 py-1.5 text-sm" value={patientId} onChange={(e) => setPatientId(Number(e.target.value))}>
            {patients.map((p) => <option key={p.patient_id} value={p.patient_id}>#{p.patient_id} {p.full_name}</option>)}
          </select>
          <input type="time" className="w-full rounded-md border px-2 py-1.5 text-sm" value={at} onChange={(e) => setAt(e.target.value)} />
          <Button onClick={runCoverage} className="w-full">Check coverage</Button>
          {coverage && (
            <div className="text-sm">
              <div>Area: {coverage.areas.map((a) => a.area_name).join(", ") || "none"}</div>
              {coverage.covered ? (
                <ul className="mt-2 space-y-1">
                  {coverage.patrol_cars.map((c) => (
                    <li key={c.patrol_schedule_id} className="flex items-center justify-between">
                      <span>🚑 {c.patrol_car.plate_number} ({c.start_time.slice(0, 5)}–{c.end_time.slice(0, 5)})</span>
                      <StatusBadge value={c.patrol_car.status} />
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-2 text-red-600">{coverage.message}</p>
              )}
            </div>
          )}
        </section>

        {/* SD-003 / SD-004 */}
        <section className="space-y-3 rounded-lg border p-4">
          <h2 className="font-medium">Today&apos;s route</h2>
          <div className="flex flex-wrap gap-2">
            {cars?.features.map((f) => f.properties && (
              <Button key={f.properties.patrol_car_id} variant="outline" size="sm" onClick={() => showRoute(f.properties!.patrol_car_id)}>
                {f.properties.plate_number}
              </Button>
            ))}
          </div>
          {route && (
            <div className="text-sm">
              <div className="mb-2 text-muted-foreground">{route.distance_km} km · ~{route.est_minutes} min · v{route.version} ({route.reason})</div>
              <ol className="space-y-1">
                {route.stops.map((s) => (
                  <li key={s.route_stop_id} className="flex justify-between">
                    <span>{s.stop_seq}. Appointment #{s.appointment_id}</span>
                    <span>ETA {time(s.eta)}{s.delay_minutes ? <span className="text-orange-600"> (+{s.delay_minutes}m)</span> : null}</span>
                  </li>
                ))}
              </ol>
            </div>
          )}
        </section>

        {/* SD-006 */}
        <section className="space-y-3 rounded-lg border p-4">
          <h2 className="font-medium">Coverage gaps</h2>
          <Button variant="outline" className="w-full" onClick={async () => setGaps(gaps ? null : await api.getCoverageGaps(DEMO_DATE))}>
            {gaps ? "Hide gaps" : "Find uncovered areas"}
          </Button>
          {gaps?.gaps.map((g) => (
            <div key={g.area.area_id} className="text-sm">
              <div className="font-medium text-red-700">{g.area.area_name}</div>
              {g.uncovered_periods.map((p) => <div key={p.starts_at}>Uncovered {time(p.starts_at)}–{time(p.ends_at)}</div>)}
              <div className="text-muted-foreground">{g.affected_appointments.length} appointment(s) affected</div>
            </div>
          ))}
        </section>
      </div>

      <MapView
        areas={areas}
        cars={cars}
        route={route}
        points={points}
        highlightAreaIds={coverage?.areas.map((a) => a.area_id)}
        gapAreaIds={gaps?.gaps.map((g) => g.area.area_id)}
        height={720}
      />
    </div>
  );
}
