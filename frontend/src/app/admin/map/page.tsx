"use client";
// Admin live map: a control screen for the patrol cars.
// Per car: status, crew on shift, doctor on board, next stop + ETA; its route by Morning / Afternoon
// with visit time and ETA (SD-003/SD-004, RT-004); live positions and routes (RT-013); TDX indicator (RT-001);
// the hospital marker; coverage check (SD-002) and coverage gaps (SD-006) side by side below.
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { MapView } from "@/components/map";
import { RoadReport } from "@/components/realtime-bits";
import { RouteBlocks, isDepot } from "@/components/route-blocks";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { isHomeVisit } from "@/lib/modality";
import type {
  AppointmentRead, AreaRead, CoverageGapReport, CoverageResult, CrewAssignmentRead, CrewMemberRead, PatientRead,
  PatrolCarPositionCollection, RouteRead, TrafficFeedStatus, TrafficImpactCollection,
} from "@/lib/types";
import { DEMO_DATE } from "@/mocks/data";
import { fmtTime, tpeDate } from "@/lib/time";

type Shift = "Morning" | "Afternoon";
type Stop = RouteRead["stops"][number];
const time = (iso: string | null | undefined) => fmtTime(iso);
const ROUTE_POLL_MS = 10_000;

/** The part of a route for one half-day: its stops, and the road line cut at the last morning stop. */
function shiftRoute(route: RouteRead, shift: Shift, startOf: (s: Stop) => string | null): RouteRead {
  const morning = (s: Stop) => (startOf(s) ?? (s.eta ? fmtTime(s.eta) : "00:00")) < "12:00";
  const stops = route.stops.filter((s) => (shift === "Morning" ? morning(s) : !morning(s)));
  const coords = (route.geometry?.coordinates ?? []) as number[][];
  const lastMorning = [...route.stops].reverse().find((s) => morning(s) && !isDepot(s));
  if (!coords.length || !lastMorning) return { ...route, stops };
  // nearest point of the line to each stop, moving forward along the line
  let from = 0, cut = coords.length - 1;
  for (const s of route.stops) {
    const [x, y] = s.point.coordinates as number[];
    let best = from, d = Infinity;
    for (let i = from; i < coords.length; i++) {
      const e = (coords[i][0] - x) ** 2 + (coords[i][1] - y) ** 2;
      if (e < d) { d = e; best = i; }
    }
    from = best;
    if (s === lastMorning) { cut = best; break; }
  }
  const line = shift === "Morning" ? coords.slice(0, cut + 1) : coords.slice(cut);
  return { ...route, stops, geometry: line.length > 1 ? { ...route.geometry!, coordinates: line as [number, number][] } : route.geometry };
}

export default function AdminMapPage() {
  const [areas, setAreas] = useState<AreaRead[]>([]);
  const [cars, setCars] = useState<PatrolCarPositionCollection>();
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [crew, setCrew] = useState<CrewMemberRead[]>([]);
  const [shifts, setShifts] = useState<CrewAssignmentRead[]>([]);
  const [appts, setAppts] = useState<AppointmentRead[]>([]);
  const [routes, setRoutes] = useState<Record<number, RouteRead>>({});
  const [hospital, setHospital] = useState<{ name: string; lon: number; lat: number } | null>(null);
  const [traffic, setTraffic] = useState<TrafficImpactCollection | null>(null);
  const [feed, setFeed] = useState<TrafficFeedStatus | null>(null);

  const [date, setDate] = useState(DEMO_DATE);
  const [live, setLive] = useState(true);
  const [carId, setCarId] = useState<number | null>(null);
  const [shift, setShift] = useState<Shift>(() => (fmtTime(new Date().toISOString()) < "12:00" ? "Morning" : "Afternoon"));
  const [planning, setPlanning] = useState(false);

  const [patientId, setPatientId] = useState(1);
  const [at, setAt] = useState("10:00");
  const [coverage, setCoverage] = useState<CoverageResult | null>(null);
  const [gaps, setGaps] = useState<CoverageGapReport | null>(null);

  // ---------- loading ----------
  const loadRoutes = useCallback(async (d: string) => {
    const list = await api.listRoutes({ route_date: d, active_only: true });
    const got = await Promise.all(list.items.map((r) => api.getRoute(r.route_id).catch(() => null)));
    setRoutes(Object.fromEntries(got.filter((r): r is RouteRead => !!r).map((r) => [r.patrol_car_id, r])));
  }, []);
  const loadDay = useCallback((d: string) => {
    api.listAppointments({ date: d, limit: 500 }).then((p) => setAppts(p.items)).catch(() => {});
    api.listCrewAssignments(d).then((p) => setShifts(p.items)).catch(() => {});
    loadRoutes(d).catch((e) => toast.error(`Couldn't load routes: ${(e as Error).message}`));
  }, [loadRoutes]);
  const reloadTraffic = useCallback(() => { api.getTrafficImpacts().then(setTraffic).catch(() => {}); }, []);

  useEffect(() => {
    api.listAreas().then((p) => setAreas(p.items)).catch((e) => toast.error((e as Error).message));
    api.getCarPositions().then(setCars).catch((e) => toast.error((e as Error).message));
    api.listPatients().then((p) => setPatients(p.items)).catch(() => {});
    api.listCrewMembers().then((p) => setCrew(p.items)).catch(() => {});
    api.getTrafficImpacts().then(setTraffic).catch(() => {});
    api.listClinics().then(async (res) => {
      const c = (Array.isArray(res) ? res : res.items)[0];
      if (!c) return;
      const loc = await api.getLocation(c.location_id);
      const [lon, lat] = loc.geometry.coordinates as number[];
      setHospital({ name: c.name, lon, lat });
    }).catch(() => {});
  }, []);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- load the day's data when the day changes
  useEffect(() => { loadDay(date); }, [date, loadDay]);

  // Live: car positions every 5 s, routes (ETAs, re-plans) every 10 s, visits every 30 s, TDX status every minute.
  useEffect(() => {
    const feedNow = () => api.getTrafficFeedStatus().then(setFeed).catch(() => {});
    // Railway runs no 5-minute TDX job, so while this page is open we ask for a fetch ourselves:
    // right away if the feed is out of date, then every 5 minutes. The status is re-read every minute.
    const fetchTdx = () => api.refreshTrafficFeed().catch(() => {});
    api.getTrafficFeedStatus().then((f) => {
      setFeed(f);
      if (f.source === "tdx" && f.is_stale) fetchTdx().then(() => setTimeout(feedNow, 45_000));
    }).catch(() => {});
    const tf = setInterval(feedNow, 60_000);
    const tr = setInterval(fetchTdx, 5 * 60_000);
    if (!live) return () => { clearInterval(tf); clearInterval(tr); };
    const t1 = setInterval(() => { api.getCarPositions().then(setCars).catch(() => {}); }, 5_000);
    const t2 = setInterval(() => { loadRoutes(date).catch(() => {}); reloadTraffic(); }, ROUTE_POLL_MS);
    const t3 = setInterval(() => { api.listAppointments({ date, limit: 500 }).then((p) => setAppts(p.items)).catch(() => {}); }, 30_000);
    return () => { clearInterval(tf); clearInterval(tr); clearInterval(t1); clearInterval(t2); clearInterval(t3); };
  }, [live, date, loadRoutes, reloadTraffic]);

  // ---------- per-car facts ----------
  const apptById = useMemo(() => new Map(appts.map((a) => [a.appointment_id, a])), [appts]);
  const nameOf = (pid?: number) => patients.find((p) => p.patient_id === pid)?.full_name ?? (pid ? `Patient #${pid}` : "");
  const visitTime = (s: Stop) => { const a = s.appointment_id ? apptById.get(s.appointment_id) : undefined; return a ? `${fmtTime(a.scheduled_start)}–${fmtTime(a.scheduled_end)}` : null; };
  const stopLabel = (s: Stop) => s.alert_id ? `🚨 Emergency (alert #${s.alert_id})` : nameOf(s.appointment_id ? apptById.get(s.appointment_id)?.patient_id : undefined) || `Appointment #${s.appointment_id}`;
  const isToday = date === tpeDate(new Date().toISOString());
  const now = new Date();

  const carFacts = (id: number) => {
    const onShift = shifts.filter((s) => s.patrol_car_id === id && (!isToday || (new Date(s.shift_start) <= now && now < new Date(s.shift_end))));
    const people = onShift.map((s) => crew.find((c) => c.crew_member_id === s.crew_member_id)).filter((c): c is CrewMemberRead => !!c);
    const visits = appts.filter((a) => a.patrol_car?.patrol_car_id === id && isHomeVisit(a.modality) && a.status !== "cancelled" && a.status !== "rescheduled")
      .sort((x, y) => x.scheduled_start.localeCompare(y.scheduled_start));
    const current = (isToday ? visits.find((a) => new Date(a.scheduled_end) > now) : null) ?? visits[0];
    const route = routes[id];
    const next = route?.stops.find((s) => !isDepot(s) && !s.arrived_at);
    return { people, doctor: current?.doctor.full_name ?? null, visits: visits.length, route, next };
  };

  const plateOf = (id: number) => cars?.features.find((f) => f.properties?.patrol_car_id === id)?.properties?.plate_number ?? `car #${id}`;
  const selected = carId ? carFacts(carId) : null;
  const shown = selected?.route ? shiftRoute(selected.route, shift, visitTime) : null;
  const trafficApptIds = [...new Set((traffic?.features ?? []).flatMap((f) => (f.properties as { affected_appointment_ids?: number[] } | null)?.affected_appointment_ids ?? []))];

  // SD-003: plan the car's route in each area it covers that weekday.
  const planNow = async (id: number) => {
    setPlanning(true);
    try {
      const weekday = new Date(`${date}T12:00:00+08:00`).getDay(); // 0 = Sunday, like the backend
      const areaIds = [...new Set((await api.listPatrolSchedules({ patrol_car_id: id })).items.filter((s) => s.day_of_week === weekday).map((s) => s.area_id))];
      if (!areaIds.length) { toast.error(`${plateOf(id)} is not scheduled in any area on ${date}.`); return; }
      let planned = 0;
      for (const area_id of areaIds) {
        try { await api.planRoute({ route_date: date, area_id, patrol_car_id: id }); planned++; } catch (e) { toast.error((e as Error).message); }
      }
      if (planned) { toast.success(`Route planned for ${plateOf(id)}`); await loadRoutes(date); }
    } catch (e) { toast.error((e as Error).message); } finally { setPlanning(false); }
  };

  const runCoverage = async () => {
    try { setCoverage(await api.getCoverage({ patient_id: patientId, at: `${date}T${at}:00+08:00` })); } catch (e) { toast.error((e as Error).message); }
  };

  const points = [
    ...patients.filter((p) => p.primary_location?.location.geometry).map((p) => {
      const [lon, lat] = p.primary_location!.location.geometry.coordinates as number[];
      return { id: `p${p.patient_id}`, lon, lat, label: `Patient #${p.patient_id} ${p.full_name}`, color: p.patient_id === patientId && coverage ? "#C2410C" : "#F59E6B" };
    }),
    ...(hospital ? [{ id: "hospital", lon: hospital.lon, lat: hospital.lat, label: `🏥 ${hospital.name}`, color: "#B5442A", big: true, permanent: true }] : []),
  ];

  const tdxLive = feed && !feed.is_stale && feed.source === "tdx";
  return (
    <div className="space-y-4">
      {/* header: day, TDX indicator, live switch, road report */}
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">Live map</h1>
        <input type="date" className="rounded-md border px-2 py-1 text-sm" value={date}
          onChange={(e) => { if (e.target.value) { setDate(e.target.value); setGaps(null); setCoverage(null); } }} />
        <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${tdxLive ? "bg-[var(--success-bg)] text-[var(--success)]" : "bg-[#EFEDE8] text-[#5C564D]"}`}
          title={feed ? `Road speeds refresh every ${feed.interval_minutes} min · ${feed.edges_with_live_speed} roads with live speed` : "Loading traffic status"}>
          {tdxLive ? "🟢" : "⚪"} Live traffic: TDX · {tdxLive ? `live, updated ${time(feed?.last_observed_at)}` : feed?.source === "tdx" ? "normal road speeds (fetching live data…)" : "normal road speeds"}
        </span>
        <label className="flex items-center gap-1 text-xs text-muted-foreground"><input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} /> Live updates (cars every 5 s, routes every 10 s)</label>
        <span className="ml-auto"><RoadReport onSaved={reloadTraffic} /></span>
      </div>

      <div className="grid grid-cols-[380px_1fr] gap-4">
        {/* car panel */}
        <div className="max-h-[720px] space-y-2 overflow-auto pr-1">
          {!cars && <p className="text-sm text-muted-foreground">Loading cars…</p>}
          {cars?.features.map((f) => {
            if (!f.properties) return null;
            const id = f.properties.patrol_car_id;
            const k = carFacts(id);
            const open = carId === id;
            return (
              <div key={id} className={`rounded-lg border text-sm ${open ? "border-[var(--brand-primary)] ring-1 ring-[var(--brand-primary)]" : ""}`}>
                <button type="button" className="w-full space-y-1 p-3 text-left hover:bg-[var(--brand-primary-soft)]" onClick={() => setCarId(open ? null : id)}>
                  <div className="flex items-center gap-2">
                    <b>🚑 {f.properties.plate_number}</b>
                    <StatusBadge value={f.properties.status} />
                    <span className="ml-auto text-xs text-muted-foreground">{open ? "▲" : "▼"}</span>
                  </div>
                  <div className="text-xs"><span className="text-muted-foreground">Crew:</span> {k.people.length ? k.people.map((c) => `${c.full_name} (${c.role.replaceAll("_", " ")})`).join(", ") : "none on shift"}</div>
                  <div className="text-xs"><span className="text-muted-foreground">Doctor on board:</span> {k.doctor ?? "–"}</div>
                  <div className="text-xs">
                    <span className="text-muted-foreground">Next stop:</span>{" "}
                    {k.next ? <>{stopLabel(k.next)} · ETA <b>{time(k.next.eta)}</b>{(k.next.delay_minutes ?? 0) > 0 && <span className="text-[var(--warning)]"> (+{k.next.delay_minutes} min)</span>}</>
                      : k.route ? "all stops done" : k.visits ? `no route yet (${k.visits} home visits)` : "no home visits"}
                  </div>
                </button>
                {open && (
                  <div className="space-y-3 border-t p-3">
                    <div className="flex gap-1">
                      {(["Morning", "Afternoon"] as Shift[]).map((s) => (
                        <Button key={s} size="sm" variant={shift === s ? "default" : "outline"} onClick={() => setShift(s)}>{s === "Morning" ? "☀️" : "🌇"} {s}</Button>
                      ))}
                    </div>
                    {k.route ? (
                      <>
                        <div className="text-xs text-muted-foreground">{k.route.distance_km} km · ~{k.route.est_minutes} min for the day · v{k.route.version} ({k.route.reason})</div>
                        <RouteBlocks route={k.route} only={shift} trafficAppts={trafficApptIds} label={stopLabel} bookedAt={visitTime} />
                      </>
                    ) : (
                      <div className="space-y-2 rounded-md bg-[var(--warning-bg)] p-3">
                        <div>No route on {date}{k.visits ? <> but <b>{k.visits} home visit(s)</b>.</> : <> and no home visits.</>}</div>
                        {k.visits > 0 && <Button size="sm" disabled={planning} onClick={() => planNow(id)}>{planning ? "Planning…" : "Plan route now"}</Button>}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        <MapView
          areas={areas}
          cars={cars}
          route={shown}
          points={points}
          traffic={traffic}
          highlightAreaIds={coverage?.areas.map((a) => a.area_id)}
          gapAreaIds={gaps?.gaps.map((g) => g.area.area_id)}
          height={720}
          stopLabel={(s, n) => {
            if (s.alert_id) return `${n}. 🚨 Emergency (alert #${s.alert_id}) · ETA ${time(s.eta)}`;
            return `${n}. ${stopLabel(s)} · visit ${visitTime(s) ?? "–"} · ${s.arrived_at ? "✓ done" : `ETA ${time(s.eta)}`}`;
          }}
        />
      </div>

      {/* coverage checks, side by side */}
      <div className="grid grid-cols-1 gap-4 rounded-lg border p-4 md:grid-cols-2">
        <section className="space-y-3">
          <h2 className="font-medium">Which car covers this patient?</h2>
          <div className="flex flex-wrap gap-2">
            <select className="min-w-56 flex-1 rounded-md border px-2 py-1.5 text-sm" value={patientId} onChange={(e) => setPatientId(Number(e.target.value))}>
              {patients.length === 0 && <option>Loading patients…</option>}
              {patients.map((p) => <option key={p.patient_id} value={p.patient_id}>#{p.patient_id} {p.full_name}</option>)}
            </select>
            <input type="time" className="rounded-md border px-2 py-1.5 text-sm" value={at} onChange={(e) => setAt(e.target.value)} />
            <Button onClick={runCoverage} disabled={patients.length === 0}>Check coverage</Button>
          </div>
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
              ) : <p className="mt-2 text-[var(--danger)]">{coverage.message}</p>}
            </div>
          )}
        </section>
        <section className="space-y-3 md:border-l md:pl-4">
          <h2 className="font-medium">Coverage gaps on {date}</h2>
          <Button variant="outline" onClick={async () => { try { setGaps(gaps ? null : await api.getCoverageGaps(date)); } catch (e) { toast.error((e as Error).message); } }}>
            {gaps ? "Hide gaps" : "Find uncovered areas"}
          </Button>
          {gaps && gaps.gaps.length === 0 && <p className="text-sm text-[var(--success)]">Every area is covered all day.</p>}
          {gaps?.gaps.map((g) => (
            <div key={g.area.area_id} className="text-sm">
              <div className="font-medium text-[var(--danger)]">{g.area.area_name}</div>
              {g.uncovered_periods.map((p) => <div key={p.starts_at}>Uncovered {time(p.starts_at)}–{time(p.ends_at)}</div>)}
              <div className="text-muted-foreground">{g.affected_appointments.length} appointment(s) affected</div>
            </div>
          ))}
        </section>
      </div>
    </div>
  );
}
