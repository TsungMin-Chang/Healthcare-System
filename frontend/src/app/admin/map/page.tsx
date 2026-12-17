"use client";
// Admin live map: SD-002 (coverage query), SD-003/SD-004 (route), SD-006 (coverage gaps), RT-013 (car positions).
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { MapView } from "@/components/map";
import { RoadReport } from "@/components/realtime-bits";
import { RouteBlocks } from "@/components/route-blocks";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import type { AppointmentRead, AreaRead, CoverageGapReport, CoverageResult, PatientRead, PatrolCarPositionCollection, RouteRead, TrafficFeedStatus, TrafficImpactCollection } from "@/lib/types";
import { DEMO_DATE } from "@/mocks/data";
import { fmtTime } from "@/lib/time";

const time = (iso: string | null | undefined) => fmtTime(iso);

export default function AdminMapPage() {
  const [areas, setAreas] = useState<AreaRead[]>([]);
  const [cars, setCars] = useState<PatrolCarPositionCollection>();
  const [patients, setPatients] = useState<PatientRead[]>([]);

  const [patientId, setPatientId] = useState(1);
  const [at, setAt] = useState("10:00");
  const [coverage, setCoverage] = useState<CoverageResult | null>(null);

  const [date, setDate] = useState(DEMO_DATE);
  const [noRoute, setNoRoute] = useState<{ car: number; plate: string; visits: number } | null>(null);
  const [planning, setPlanning] = useState(false);
  const [route, setRoute] = useState<RouteRead | null>(null);
  const [routeAppts, setRouteAppts] = useState<AppointmentRead[]>([]);
  const [traffic, setTraffic] = useState<TrafficImpactCollection | null>(null);
  const [feed, setFeed] = useState<TrafficFeedStatus | null>(null);
  const [gaps, setGaps] = useState<CoverageGapReport | null>(null);
  const [live, setLive] = useState(true);

  // RT-013: car positions every 5 seconds (simulated GPS)
  useEffect(() => {
    if (!live) return;
    const t = setInterval(() => { api.getCarPositions().then(setCars).catch(() => {}); }, 5000);
    return () => clearInterval(t);
  }, [live]);
  const reloadTraffic = useCallback(() => { api.getTrafficImpacts().then(setTraffic).catch(() => {}); }, []);

  useEffect(() => {
    api.listAreas().then((p) => setAreas(p.items)).catch((e) => toast.error((e as Error).message));
    api.getCarPositions().then(setCars).catch((e) => toast.error((e as Error).message));
    api.listPatients().then((p) => setPatients(p.items)).catch((e) => toast.error((e as Error).message));
    api.getTrafficImpacts().then(setTraffic).catch(() => {});
    api.getTrafficFeedStatus().then(setFeed).catch(() => {});
  }, []);

  const runCoverage = async () => {
    try {
      setCoverage(await api.getCoverage({ patient_id: patientId, at: `${date}T${at}:00+08:00` }));
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const plateOf = (id: number) => cars?.features.find((f) => f.properties?.patrol_car_id === id)?.properties?.plate_number ?? `car #${id}`;
  const showRoute = async (patrol_car_id: number) => {
    setNoRoute(null);
    const list = await api.listRoutes({ patrol_car_id, route_date: date, active_only: true });
    if (!list.items.length) {
      setRoute(null);
      const visits = (await api.listAppointments({ patrol_car_id, date }).catch(() => ({ items: [] as AppointmentRead[] }))).items;
      const homeVisits = visits.filter((v) => v.modality === "Offline" && v.status !== "cancelled").length;
      setNoRoute({ car: patrol_car_id, plate: plateOf(patrol_car_id), visits: homeVisits });
      return;
    }
    setRoute(await api.getRoute(list.items[0].route_id));
    // booked times of the car's visits, to compare with the planned arrival times
    setRouteAppts((await api.listAppointments({ patrol_car_id, date })).items);
  };

  // SD-003: plan the car's route in each area it covers that weekday.
  const planNow = async () => {
    if (!noRoute) return;
    setPlanning(true);
    try {
      const weekday = new Date(`${date}T12:00:00+08:00`).getDay(); // 0 = Sunday, like the backend
      const areaIds = [...new Set((await api.listPatrolSchedules({ patrol_car_id: noRoute.car })).items.filter((s) => s.day_of_week === weekday).map((s) => s.area_id))];
      if (!areaIds.length) { toast.error(`${noRoute.plate} is not scheduled in any area on ${date}.`); return; }
      let planned = 0;
      for (const area_id of areaIds) {
        try { await api.planRoute({ route_date: date, area_id, patrol_car_id: noRoute.car }); planned++; } catch (e) { toast.error((e as Error).message); }
      }
      if (planned) { toast.success(`Route planned for ${noRoute.plate}`); await showRoute(noRoute.car); }
    } catch (e) { toast.error((e as Error).message); } finally { setPlanning(false); }
  };

  const trafficAppts = new Set<number>();
  for (const f of traffic?.features ?? []) for (const id of ((f.properties as { affected_appointment_ids?: number[] } | null)?.affected_appointment_ids ?? [])) trafficAppts.add(id);
  const trafficApptIds = [...trafficAppts];

  // Some patients have no home on file (real data): leave them off the map.
  const points = patients.filter((p) => p.primary_location?.location.geometry).map((p) => {
    const [lon, lat] = p.primary_location!.location.geometry.coordinates as number[];
    return { id: `p${p.patient_id}`, lon, lat, label: `Patient #${p.patient_id} ${p.full_name}`, color: p.patient_id === patientId ? "#C2410C" : "#F59E6B" };
  });

  return (
    <div className="grid grid-cols-[340px_1fr] gap-6">
      <div className="space-y-6">
        <h1 className="text-2xl font-semibold">Live map</h1>
        <label className="flex items-center gap-2 text-sm text-muted-foreground">Day
          <input type="date" className="rounded-md border px-2 py-1 text-[var(--foreground)]" value={date}
            onChange={(e) => { if (e.target.value) { setDate(e.target.value); setRoute(null); setNoRoute(null); setGaps(null); setCoverage(null); } }} />
        </label>

        {/* SD-002 */}
        <section className="space-y-3 rounded-lg border p-4">
          <h2 className="font-medium">Which car covers this patient?</h2>
          <select className="w-full rounded-md border px-2 py-1.5 text-sm" value={patientId} onChange={(e) => setPatientId(Number(e.target.value))}>
            {patients.length === 0 && <option>Loading patients…</option>}
            {patients.map((p) => <option key={p.patient_id} value={p.patient_id}>#{p.patient_id} {p.full_name}</option>)}
          </select>
          <input type="time" className="w-full rounded-md border px-2 py-1.5 text-sm" value={at} onChange={(e) => setAt(e.target.value)} />
          <Button onClick={runCoverage} disabled={patients.length === 0} className="w-full">Check coverage</Button>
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
            <h2 className="font-medium">Route for {date}</h2>
            {feed && (
              <span className={`rounded-full px-2 py-0.5 text-xs ${feed.is_stale ? "bg-[var(--warning-bg)] text-[var(--warning)]" : "bg-[var(--success-bg)] text-[var(--success)]"}`}
                title={`Road speeds refresh every ${feed.interval_minutes} min`}>
                traffic: {feed.source === "tdx" ? "live (TDX)" : feed.source}{feed.is_stale ? " · out of date" : ""}
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <label className="flex items-center gap-1"><input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} /> Live car positions (every 5 s)</label>
            <RoadReport onSaved={reloadTraffic} />
          </div>
          <div className="flex flex-wrap gap-2">
            {cars?.features.map((f) => f.properties && (
              <Button key={f.properties.patrol_car_id} variant="outline" size="sm" onClick={() => showRoute(f.properties!.patrol_car_id)}>
                {f.properties.plate_number}
              </Button>
            ))}
          </div>
          {noRoute && (
            <div className="space-y-2 rounded-md bg-[var(--warning-bg)] p-3 text-sm">
              <div><b>{noRoute.plate}</b> has no route on {date}{noRoute.visits ? <> but <b>{noRoute.visits} home visit(s)</b>.</> : <> and no home visits.</>}</div>
              {noRoute.visits > 0 && <Button size="sm" disabled={planning} onClick={planNow}>{planning ? "Planning…" : "Plan route now"}</Button>}
            </div>
          )}
          {route && (
            <div className="text-sm">
              <div className="mb-2 text-muted-foreground">{route.distance_km} km · ~{route.est_minutes} min · v{route.version} ({route.reason})</div>
              <RouteBlocks route={route} trafficAppts={trafficApptIds} label={(s) => { if (s.alert_id) return `🚨 Emergency (alert #${s.alert_id})`; const a = routeAppts.find((x) => x.appointment_id === s.appointment_id); return patients.find((p) => p.patient_id === a?.patient_id)?.full_name ?? `Appointment #${s.appointment_id}`; }} bookedAt={(s) => { const a = routeAppts.find((x) => x.appointment_id === s.appointment_id); return a ? fmtTime(a.scheduled_start) : null; }} />
            </div>
          )}
        </section>

        {/* SD-006 */}
        <section className="space-y-3 rounded-lg border p-4">
          <h2 className="font-medium">Coverage gaps</h2>
          <Button variant="outline" className="w-full" onClick={async () => setGaps(gaps ? null : await api.getCoverageGaps(date))}>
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
        stopLabel={(s, n) => {
          if (s.alert_id) return `${n}. 🚨 Emergency (alert #${s.alert_id}) · ETA ${time(s.eta)}`;
          const a = routeAppts.find((x) => x.appointment_id === s.appointment_id);
          const who = patients.find((p) => p.patient_id === a?.patient_id)?.full_name ?? `Appointment #${s.appointment_id}`;
          return `${n}. ${who} · booked ${a ? time(a.scheduled_start) : "–"} · ${s.arrived_at ? "✓ done" : `ETA ${time(s.eta)}`}`;
        }}
      />
    </div>
  );
}

