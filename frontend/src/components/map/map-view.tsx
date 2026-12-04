"use client";
// Leaflet map. Never import this file directly in a page: use components/map/index.tsx,
// which loads it in the browser only (Leaflet needs `window`).
import { CircleMarker, GeoJSON, MapContainer, Polyline, TileLayer, Tooltip } from "react-leaflet";
import type { AreaRead, PatrolCarPositionCollection, RouteRead } from "@/lib/types";
import { CAR_COLORS } from "@/components/status-badge";

export type MapPoint = { id: string | number; lon: number; lat: number; label: string; color?: string };

export type MapViewProps = {
  areas?: AreaRead[];
  highlightAreaIds?: number[]; // e.g. areas covering a patient (blue)
  gapAreaIds?: number[]; // uncovered areas (red)
  cars?: PatrolCarPositionCollection;
  route?: RouteRead | null;
  points?: MapPoint[]; // patients, alerts, ...
  height?: number;
};

const ll = (c: number[]) => [c[1], c[0]] as [number, number]; // GeoJSON is [lon, lat]; Leaflet wants [lat, lon]

export default function MapView({ areas = [], highlightAreaIds = [], gapAreaIds = [], cars, route, points = [], height = 560 }: MapViewProps) {
  return (
    <MapContainer center={[24.805, 120.99]} zoom={13} style={{ height, width: "100%" }} className="rounded-lg border">
      <TileLayer attribution="&copy; OpenStreetMap contributors" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />

      {areas.map((a) => {
        const gap = gapAreaIds.includes(a.area_id);
        const hi = highlightAreaIds.includes(a.area_id);
        const color = gap ? "#dc2626" : hi ? "#2563eb" : "#64748b";
        return (
          <GeoJSON
            key={`${a.area_id}-${gap}-${hi}`}
            data={a.geometry as GeoJSON.MultiPolygon}
            style={{ color, weight: hi || gap ? 3 : 1.5, fillOpacity: gap ? 0.25 : hi ? 0.15 : 0.05 }}
          >
            <Tooltip sticky>{a.area_name}</Tooltip>
          </GeoJSON>
        );
      })}

      {route?.geometry && (
        <Polyline positions={(route.geometry.coordinates as number[][]).map(ll)} pathOptions={{ color: "#0284c7", weight: 5, opacity: 0.8 }} />
      )}
      {route?.stops.map((s) => (
        <CircleMarker key={s.route_stop_id} center={ll(s.point.coordinates as number[])} radius={11}
          pathOptions={{ color: s.reachable ? "#0284c7" : "#dc2626", fillColor: "#fff", fillOpacity: 1, weight: 3 }}>
          <Tooltip permanent direction="center" className="!border-0 !bg-transparent !shadow-none font-bold">{s.stop_seq}</Tooltip>
        </CircleMarker>
      ))}

      {points.map((p) => (
        <CircleMarker key={p.id} center={[p.lat, p.lon]} radius={7} pathOptions={{ color: p.color ?? "#be185d", fillOpacity: 0.9 }}>
          <Tooltip>{p.label}</Tooltip>
        </CircleMarker>
      ))}

      {cars?.features.map((f) =>
        f.geometry && f.properties ? (
          <CircleMarker key={f.properties.patrol_car_id} center={ll(f.geometry.coordinates as number[])} radius={9}
            pathOptions={{ color: "#111", weight: 2, fillColor: CAR_COLORS[f.properties.status], fillOpacity: 1 }}>
            <Tooltip>🚑 {f.properties.plate_number} · {f.properties.status.replace("_", " ")}</Tooltip>
          </CircleMarker>
        ) : null,
      )}
    </MapContainer>
  );
}
