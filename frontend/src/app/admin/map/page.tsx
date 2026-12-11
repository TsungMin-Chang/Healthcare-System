"use client";
// Admin live map: SD-002 (coverage query), SD-003/SD-004 (route), SD-006 (coverage gaps), RT-013 (car positions).
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { MapView } from "@/components/map";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import type { AppointmentRead, AreaRead, CoverageGapReport, CoverageResult, PatientRead, PatrolCarPositionCollection, RouteRead, TrafficFeedStatus, TrafficImpactCollection } from "@/lib/types";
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
  const [routeAppts, setRouteAppts] = useState<AppointmentRead[]>([]);
  const [traffic, setTraffic] = useState<TrafficImpactCollection | null>(null);
  const [feed, setFeed] = useState<TrafficFeedStatus | null>(null);
  const [gaps, setGaps] = useState<CoverageGapReport | null>(null);

  useEffect(() => {
    api.listAreas().then((p) => setAreas(p.items));
    api.getCarPositions().then(setCars);
    api.listPatients().then((p) => setPatients(p.items));
    api.getTrafficImpacts().then(setTraffic).catch(() => {});
    api.getTrafficFeedStatus().then(setFeed).catch(() => {});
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
    // booked times of the car's visits, to compare with the planned arrival times
    setRouteAppts((await api.listAppointments({ patrol_car_id, date: DEMO_DATE })).items);
  };

  const trafficAppts = new Set<number>();
  for (const f of traffic?.features ?? []) for (const id of ((f.properties as { affected_appointment_ids?: number[] } | null)?.affected_appointment_ids ?? [])) trafficAppts.add(id);
  const trafficApptIds = [...trafficAppts];

  const points = patients.map((p) => {
    const [lon, lat] = p.primary_location!.location.geometry.coordinates as number[];
    return { id: `p${p.patient_id}`, lon, lat, label: `Patient #${p.patient_id} ${p.full_name}`, color: p.patient_id === patientId ? "#C2410C" : "#F59E6B" };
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
          <div className="flex items-center justify-between">
            <h2 className="font-medium">Route for {DEMO_DATE}</h2>
            {feed && (
              <span className={`rounded-full px-2 py-0.5 text-xs ${feed.is_stale ? "bg-[var(--warning-bg)] text-[var(--warning)]" : "bg-[var(--success-bg)] text-[var(--success)]"}`}
                title={`Road speeds refresh every ${feed.interval_minutes} min`}>
                traffic: {feed.source === "tdx" ? "live (TDX)" : feed.source}{feed.is_stale ? " · out of date" : ""}
              </span>
            )}
          </div>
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
              <RouteBlocks route={route} appts={routeAppts} patients={patients} trafficAppts={trafficApptIds} />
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
        traffic={traffic}
        highlightAreaIds={coverage?.areas.map((a) => a.area_id)}
        gapAreaIds={gaps?.gaps.map((g) => g.area.area_id)}
        height={720}
      />
    </div>
  );
}

/** The route split into a morning and an afternoon block (SD-003 v3), with booked time vs planned arrival. */
function RouteBlocks({ route, appts, patients, trafficAppts }: { route: RouteRead; appts: AppointmentRead[]; patients: PatientRead[]; trafficAppts: number[] }) {
  const booked = new Map(appts.map((a) => [a.appointment_id, a]));
  const rows = route.stops.map((s) => {
    const a = s.appointment_id ? booked.get(s.appointment_id) : undefined;
    const bookedAt = a ? a.scheduled_start.slice(11, 16) : null;
    return { s, a, bookedAt, morning: (bookedAt ?? s.eta?.slice(11, 16) ?? "00:00") < "12:00" };
  });
  const blocks = [
    { title: "☀️ Morning", note: "visits booked before 12:00", rows: rows.filter((r) => r.morning) },
    { title: "🌇 Afternoon", note: "starts from the last morning stop", rows: rows.filter((r) => !r.morning) },
  ];
  return (
    <div className="space-y-3">
      {blocks.map((b) => b.rows.length > 0 && (
        <div key={b.title}>
          <div className="mb-1 text-xs font-semibold">{b.title} <span className="font-normal text-muted-foreground">· {b.note}</span></div>
          <ol className="space-y-1.5">
            {b.rows.map(({ s, a, bookedAt }) => {
              const eta = s.eta ? s.eta.slice(11, 16) : "–";
              const late = (s.delay_minutes ?? 0) > 0;
              const early = !late && bookedAt && eta < bookedAt;
              const name = patients.find((p) => p.patient_id === a?.patient_id)?.full_name;
              return (
                <li key={s.route_stop_id} className="rounded-md border px-2 py-1.5">
                  <div className="flex justify-between gap-2">
                    <span><b>{s.stop_seq}.</b> {name ?? `Appointment #${s.appointment_id}`}</span>
                    <span>ETA <b>{eta}</b></span>
                  </div>
                  <div className="flex justify-between gap-2 text-xs text-muted-foreground">
                    <span>booked {bookedAt ?? "–"}</span>
                    {late ? (
                      <span className="text-[var(--warning)]">+{s.delay_minutes} min{s.appointment_id && trafficAppts.includes(s.appointment_id) ? " · traffic" : ""}</span>
                    ) : early ? (
                      <span className="text-[var(--info)]">early: no waiting in a block</span>
                    ) : (
                      <span className="text-[var(--success)]">on time</span>
                    )}
                  </div>
                  {!s.reachable && <div className="text-xs text-[var(--danger)]">Cannot be reached by road</div>}
                </li>
              );
            })}
          </ol>
        </div>
      ))}
      {(route.unreachable?.length ?? 0) > 0 && (
        <div className="text-xs text-[var(--danger)]">{route.unreachable!.length} stop(s) left out: no road connection.</div>
      )}
    </div>
  );
}
