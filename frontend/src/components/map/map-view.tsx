"use client";
// Leaflet map. Never import this file directly in a page: use components/map/index.tsx,
// which loads it in the browser only (Leaflet needs `window`).
import { useEffect } from "react";
import L from "leaflet";
import { CircleMarker, GeoJSON, MapContainer, Marker, Pane, Polyline, TileLayer, Tooltip, useMap } from "react-leaflet";
import { isDepot, stopNumbers } from "@/components/route-blocks";
import type { AreaRead, PatrolCarPositionCollection, RouteRead, TrafficImpactCollection } from "@/lib/types";
import { CAR_COLORS } from "@/components/status-badge";

export type MapPoint = { id: string | number; lon: number; lat: number; label: string; color?: string; big?: boolean; permanent?: boolean };

export type MapViewProps = {
  areas?: AreaRead[];
  highlightAreaIds?: number[]; // e.g. areas covering a patient (blue)
  gapAreaIds?: number[]; // uncovered areas (red)
  cars?: PatrolCarPositionCollection;
  route?: RouteRead | null;
  points?: MapPoint[]; // patients, alerts, ...
  traffic?: TrafficImpactCollection | null; // slow (amber) or blocked (red) road segments
  stopLabel?: (stop: RouteRead["stops"][number], n: number) => string; // hover text of a route stop, e.g. patient + times
  carLabels?: Record<number, string>; // patrol_car_id -> always-visible label (e.g. dispatch rank)
  height?: number;
};

const ll = (c: number[]) => [c[1], c[0]] as [number, number]; // GeoJSON is [lon, lat]; Leaflet wants [lat, lon]

export default function MapView({ areas = [], highlightAreaIds = [], gapAreaIds = [], cars, route, points = [], traffic, stopLabel, carLabels, height = 560 }: MapViewProps) {
  // Cars parked at the same spot (e.g. one depot) would hide each other: fan them out slightly.
  const seen = new Map<string, number>();
  const carPos = (c: number[]) => {
    const k = `${c[0].toFixed(5)},${c[1].toFixed(5)}`;
    const n = seen.get(k) ?? 0;
    seen.set(k, n + 1);
    return n === 0 ? c : [c[0] + 0.0006 * Math.cos(n * 2.1), c[1] + 0.0006 * Math.sin(n * 2.1)];
  };
  return (
    <MapContainer center={[24.805, 120.99]} zoom={13} style={{ height, width: "100%" }} className="rounded-lg border">
      <TileLayer attribution="&copy; OpenStreetMap contributors" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />

      {areas.map((a) => {
        const gap = gapAreaIds.includes(a.area_id);
        const hi = highlightAreaIds.includes(a.area_id);
        const color = gap ? "#B91C1C" : hi ? "#1E3A8A" : "#1D4ED8"; // palette: uncovered red, highlighted navy, area blue
        return (
          <GeoJSON
            key={`${a.area_id}-${gap}-${hi}`}
            data={a.geometry as GeoJSON.MultiPolygon}
            style={{ color, weight: hi || gap ? 4 : 2, fillOpacity: gap ? 0.18 : hi ? 0.3 : 0.12, dashArray: gap ? "6 4" : undefined }}
          >
            <Tooltip sticky pane="tooltipPane">{a.area_name}</Tooltip>
          </GeoJSON>
        );
      })}

      {route?.geometry && (
        <>
          <Polyline positions={(route.geometry.coordinates as number[][]).map(ll)} pathOptions={{ color: "#FFFFFF", weight: 9, opacity: 1 }} />
          <Polyline positions={(route.geometry.coordinates as number[][]).map(ll)} pathOptions={{ color: "#0A2E57", weight: 5, opacity: 1 }} />
        </>
      )}
      {traffic?.features.map((f, i) => {
        const p = (f.properties ?? {}) as { is_blocked?: boolean; traffic_event_id?: number; event_type?: string; ends_at?: string | null };
        const coords = (f.geometry as { coordinates: number[][] } | null)?.coordinates ?? [];
        const until = p.ends_at ? ` · until ${new Date(p.ends_at).toLocaleTimeString("en-GB", { timeZone: "Asia/Taipei", hour: "2-digit", minute: "2-digit" })}` : "";
        // The backend's features carry no top-level id: key by the traffic event.
        return (
          <Polyline key={p.traffic_event_id ?? `t${i}`} positions={coords.map(ll)} pathOptions={{ color: p.is_blocked ? "#C62828" : "#A35200", weight: 8, opacity: 0.85, dashArray: "8 6" }}>
            <Tooltip sticky pane="tooltipPane">{p.is_blocked ? "⛔ Road blocked" : "🐢 Slow traffic"}{p.event_type ? ` · ${p.event_type}` : ""}{until}</Tooltip>
          </Polyline>
        );
      })}
      {/* Route stops (numbered from 1, in visiting order) and the start point sit above patients and cars. */}
      <Pane name="stops" style={{ zIndex: 470 }}>
        {route?.geometry && (route.geometry.coordinates as number[][]).length > 0 && !route.stops.some(isDepot) && (
          <CircleMarker center={ll((route.geometry.coordinates as number[][])[0])} radius={8}
            pathOptions={{ color: "#0A2E57", fillColor: "#0A2E57", fillOpacity: 1, weight: 2 }}>
            <Tooltip pane="tooltipPane">▶ Start (depot)</Tooltip>
          </CircleMarker>
        )}
        {route && (() => {
          const nums = stopNumbers(route.stops);
          return route.stops.map((s, i) => isDepot(s) ? (
            <CircleMarker key={s.route_stop_id} center={ll(s.point.coordinates as number[])} radius={8}
              pathOptions={{ color: "#0A2E57", fillColor: "#0A2E57", fillOpacity: 1, weight: 2 }}>
              <Tooltip pane="tooltipPane">🏠 Depot · {i === 0 ? "leaves" : "back"} {s.eta ? new Date(s.eta).toLocaleTimeString("en-GB", { timeZone: "Asia/Taipei", hour: "2-digit", minute: "2-digit" }) : ""}</Tooltip>
            </CircleMarker>
          ) : (
            // The number is drawn inside the marker, so the hover tooltip is free for the stop's details.
            <Marker key={s.route_stop_id} position={ll(s.point.coordinates as number[])} pane="stops" icon={stopIcon(nums[i]!, s.reachable)}>
              <Tooltip pane="tooltipPane" direction="top" offset={[0, -12]}>
                {stopLabel ? stopLabel(s, nums[i]!) : `Stop ${nums[i]}`}{!s.reachable && " · ⚠ not reachable by road"}
              </Tooltip>
            </Marker>
          ));
        })()}
      </Pane>

      {/* Patients and cars sit in their own layers above the areas, so hovering a dot shows the dot, not the area. */}
      <Pane name="points" style={{ zIndex: 450 }}>
      {points.map((p) => (
        <CircleMarker key={p.id} center={[p.lat, p.lon]} radius={p.big ? 11 : 7} pathOptions={{ color: p.big ? "#111" : "#FFFFFF", weight: 2, fillColor: p.color ?? "#C2410C", fillOpacity: 1 }}>
          <Tooltip pane="tooltipPane" permanent={p.permanent} direction={p.permanent ? "right" : undefined} offset={p.permanent ? [12, 0] : undefined}>{p.label}</Tooltip>
        </CircleMarker>
      ))}
      </Pane>

      <Pane name="cars" style={{ zIndex: 460 }}>
      {cars?.features.map((f) =>
        f.geometry && f.properties ? (
          <CircleMarker key={f.properties.patrol_car_id} center={ll(carPos(f.geometry.coordinates as number[]))} radius={9}
            pathOptions={{ color: "#111", weight: 2, fillColor: CAR_COLORS[f.properties.status], fillOpacity: 1 }}>
            {carLabels?.[f.properties.patrol_car_id] ? (
              <Tooltip pane="tooltipPane" permanent direction="right" offset={[10, 0]}>{carLabels[f.properties.patrol_car_id]}</Tooltip>
            ) : (
              <Tooltip pane="tooltipPane">🚑 {f.properties.plate_number} · {f.properties.status.replace("_", " ")}</Tooltip>
            )}
          </CircleMarker>
        ) : null,
      )}
      </Pane>
      <MapLegend />
      <FitToRoute route={route} />
    </MapContainer>
  );
}

/** Colour key in the map's bottom-left corner. */
function MapLegend() {
  const dot = (fill: string, ring = "#111") => (
    <span className="inline-block size-3 rounded-full" style={{ background: fill, border: `2px solid ${ring}` }} />
  );
  const items: [React.ReactNode, string][] = [
    [dot("#0A2E57", "#0A2E57"), "route start / depot"],
    [<span key="n" className="inline-flex size-4 items-center justify-center rounded-full border-2 border-[#0A2E57] bg-white text-[9px] font-bold">1</span>, "route stop"],
    [dot("#F59E6B", "#fff"), "patient home"],
    [dot(CAR_COLORS.idle), "car idle"],
    [dot(CAR_COLORS.en_route), "en route"],
    [dot(CAR_COLORS.on_visit), "on visit"],
    [dot(CAR_COLORS.unavailable), "unavailable"],
    [<span key="b" className="inline-block h-0 w-4 border-t-2 border-dashed border-[#C62828]" />, "blocked road"],
    [<span key="s" className="inline-block h-0 w-4 border-t-2 border-dashed border-[#A35200]" />, "slow traffic"],
  ];
  return (
    <div className="leaflet-bottom leaflet-left">
      <div className="leaflet-control m-2 flex flex-wrap gap-x-3 gap-y-1 rounded-md bg-white/90 px-2 py-1 text-xs shadow">
        {items.map(([icon, label]) => <span key={label} className="flex items-center gap-1">{icon}{label}</span>)}
      </div>
    </div>
  );
}

/** When a route is picked, zoom the map to it (start, line and stops). */
function FitToRoute({ route }: { route?: RouteRead | null }) {
  const map = useMap();
  // Re-fit only when another route or set of stops is shown, not on every live refresh.
  const key = route ? `${route.route_id}|${route.stops.map((s) => s.route_stop_id).join(",")}` : "";
  useEffect(() => {
    if (!route) return;
    const pts = [
      ...((route.geometry?.coordinates ?? []) as number[][]),
      ...route.stops.map((s) => s.point.coordinates as number[]),
    ].map(ll);
    if (pts.length) map.fitBounds(pts, { padding: [40, 40], maxZoom: 16 });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed on the route's identity on purpose
  }, [key, map]);
  return null;
}

/** A white numbered circle (route stop); red ring when the stop can't be reached. */
function stopIcon(n: number, reachable: boolean) {
  return L.divIcon({
    className: "",
    iconSize: [24, 24],
    iconAnchor: [12, 12],
    html: `<div style="width:24px;height:24px;border-radius:9999px;background:#fff;border:3px solid ${reachable ? "#0A2E57" : "#B91C1C"};display:flex;align-items:center;justify-content:center;font:700 12px/1 sans-serif;color:#0A2E57">${n}</div>`,
  });
}
