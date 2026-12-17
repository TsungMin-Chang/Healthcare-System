"use client";
// Click on the map to choose a location (e.g. a new patient's home). Load through components/map/index.tsx.
import { CircleMarker, MapContainer, TileLayer, useMapEvents, Tooltip } from "react-leaflet";

function ClickHandler({ onPick }: { onPick: (lon: number, lat: number) => void }) {
  useMapEvents({ click: (e) => onPick(e.latlng.lng, e.latlng.lat) });
  return null;
}

export default function MapPicker({ value, onPick, height = 320, current, currentLabel = "Current location" }: {
  value: [number, number] | null;
  onPick: (lon: number, lat: number) => void;
  height?: number;
  current?: [number, number] | null; // [lon, lat] of what is on file now, shown in teal and centred on
  currentLabel?: string;
}) {
  return (
    <MapContainer center={current ? [current[1], current[0]] : [24.805, 120.99]} zoom={current ? 15 : 13} style={{ height, width: "100%", cursor: "crosshair" }} className="rounded-lg border">
      <TileLayer attribution="&copy; OpenStreetMap contributors" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
      <ClickHandler onPick={onPick} />
      {current && (
        <CircleMarker center={[current[1], current[0]]} radius={9} pathOptions={{ color: "#FFFFFF", weight: 3, fillColor: "#0F6B63", fillOpacity: 1 }}>
          <Tooltip permanent direction="top" offset={[0, -10]}>{currentLabel}</Tooltip>
        </CircleMarker>
      )}
      {value && (
        <CircleMarker center={[value[1], value[0]]} radius={10} pathOptions={{ color: "#FFFFFF", weight: 3, fillColor: "#C2410C", fillOpacity: 1 }}>
          {current && <Tooltip permanent direction="top" offset={[0, -10]}>New</Tooltip>}
        </CircleMarker>
      )}
    </MapContainer>
  );
}
