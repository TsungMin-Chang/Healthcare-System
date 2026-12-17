"use client";
// C. Crew: today's route for my car, as the driver sees it.
// SD-003 (route in morning/afternoon blocks), SD-005 (fastest road route + travel time to the next stop).
// Crew see addresses and times only, never medical details (SY-002).
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { MapView } from "@/components/map";
import { ShowGraph } from "@/components/graph/show-graph";
import { RoadReport } from "@/components/realtime-bits";
import { RouteBlocks } from "@/components/route-blocks";
import { StatusBadge } from "@/components/status-badge";
import * as api from "@/lib/api";
import type { CrewAppointmentRead, PatrolCarPositionCollection, RouteRead, TrafficImpactCollection, TravelEstimate } from "@/lib/types";
import { DEMO_DATE } from "@/mocks/data";
import { fmtTime } from "@/lib/time";

export default function CrewRoutePage() {
  const [visits, setVisits] = useState<CrewAppointmentRead[]>([]);
  const [route, setRoute] = useState<RouteRead | null>(null);
  const [traffic, setTraffic] = useState<TrafficImpactCollection | null>(null);
  const [cars, setCars] = useState<PatrolCarPositionCollection>();
  const [next, setNext] = useState<TravelEstimate | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const v = (await api.listMyCrewVisits(DEMO_DATE)).items;
        setVisits(v);
        const car = v[0]?.patrol_car;
        if (car) {
          const list = await api.listRoutes({ patrol_car_id: car.patrol_car_id, route_date: DEMO_DATE, active_only: true });
          if (list.items[0]) {
            const r = await api.getRoute(list.items[0].route_id);
            setRoute(r);
            const nextStop = r.stops.find((s) => !s.arrived_at);
            if (nextStop) setNext(await api.getTravelEstimate(car.patrol_car_id, nextStop.location_id));
          }
        }
        setTraffic(await api.getTrafficImpacts().catch(() => null));
        setCars(await api.getCarPositions().catch(() => undefined));
      } catch (e) {
        toast.error((e as Error).message);
      } finally {
        setLoaded(true);
      }
    })();
  }, []);

  const car = visits[0]?.patrol_car;
  const visitOf = (apptId?: number | null) => visits.find((v) => v.appointment_id === apptId);
  const nextStop = route?.stops.find((s) => !s.arrived_at);
  const myCar = cars && car ? { ...cars, features: cars.features.filter((f) => f.properties?.patrol_car_id === car.patrol_car_id) } : undefined;

  if (loaded && !car) return <p className="text-sm text-muted-foreground">You have no visits on {DEMO_DATE}.</p>;

  return (
    <div className="grid grid-cols-[360px_1fr] gap-6">
      <div className="space-y-5">
        <div>
          <h1 className="text-2xl font-semibold">My route</h1>
          {car && <p className="text-sm text-muted-foreground">🚑 {car.plate_number} · {DEMO_DATE} · <StatusBadge value={car.status} /></p>}
        </div>

        {/* SD-005: where to drive next, and how long it takes by road */}
        {nextStop && (
          <section className="space-y-1 rounded-lg border border-[var(--brand-primary)] bg-[var(--brand-primary-soft)] p-4 text-sm">
            <div className="text-xs font-semibold uppercase text-[var(--brand-primary)]">Next stop</div>
            <div className="text-base font-semibold">{nextStop.alert_id ? "🚨 Emergency · " : ""}{visitOf(nextStop.appointment_id)?.location.address ?? `Stop ${nextStop.stop_seq}`}</div>
            <div>Booked {fmtTime(visitOf(nextStop.appointment_id)?.scheduled_start)} · planned arrival {fmtTime(nextStop.eta)}</div>
            {next && (
              <div className="text-muted-foreground">
                {next.distance_km} km · about {Math.round(next.travel_minutes)} min by road
                {next.uses_live_traffic ? " (live traffic)" : " (normal road speeds)"}
              </div>
            )}
          </section>
        )}

        {route && (
          <section className="space-y-2 rounded-lg border p-4 text-sm">
            <div className="text-muted-foreground">{route.distance_km} km · ~{route.est_minutes} min · {route.stops.length} stops</div>
            <RouteBlocks
              route={route}
              trafficAppts={(traffic?.features ?? []).flatMap((f) => (f.properties as { affected_appointment_ids?: number[] } | null)?.affected_appointment_ids ?? [])}
              label={(s) => (s.alert_id ? "🚨 Emergency · " : "") + (visitOf(s.appointment_id)?.location.address ?? (s.alert_id ? "see Notifications for the address" : `Stop ${s.stop_seq}`))}
              bookedAt={(s) => { const v = visitOf(s.appointment_id); return v ? fmtTime(v.scheduled_start) : null; }}
            />
          </section>
        )}
        <RoadReport onSaved={() => api.getTrafficImpacts().then(setTraffic).catch(() => {})} />
        {car && <ShowGraph type="patrol_car" id={car.patrol_car_id} label="Show my car in the graph" height={360} />}
        <p className="text-xs text-muted-foreground">You see addresses and times only. Medical details stay with the doctor.</p>
      </div>

      <MapView route={route} cars={myCar} traffic={traffic} height={720}
        stopLabel={(s, n) => `${n}. ${s.alert_id ? "🚨 Emergency · " : ""}${visitOf(s.appointment_id)?.location.address ?? "Stop"} · ${s.arrived_at ? "✓ done" : `ETA ${fmtTime(s.eta)}`}`} />
    </div>
  );
}
