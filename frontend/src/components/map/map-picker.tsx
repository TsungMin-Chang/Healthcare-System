"use client";
// Click on the map to choose a location (e.g. a new patient's home). Load through components/map/index.tsx.
import { CircleMarker, MapContainer, TileLayer, useMapEvents } from "react-leaflet";

function ClickHandler({ onPick }: { onPick: (lon: number, lat: number) => void }) {
  useMapEvents({ click: (e) => onPick(e.latlng.lng, e.latlng.lat) });
  return null;
}

export default function MapPicker({ value, onPick, height = 320 }: { value: [number, number] | null; onPick: (lon: number, lat: number) => void; height?: number }) {
  return (
    <MapContainer center={[24.805, 120.99]} zoom={13} style={{ height, width: "100%", cursor: "crosshair" }} className="rounded-lg border">
      <TileLayer attribution="&copy; OpenStreetMap contributors" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
      <ClickHandler onPick={onPick} />
      {value && <CircleMarker center={[value[1], value[0]]} radius={10} pathOptions={{ color: "#FFFFFF", weight: 3, fillColor: "#C2410C", fillOpacity: 1 }} />}
    </MapContainer>
  );
}
