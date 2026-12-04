"use client";
import dynamic from "next/dynamic";

// Browser-only import: Leaflet crashes during server rendering ("window is not defined").
export const MapView = dynamic(() => import("./map-view"), {
  ssr: false,
  loading: () => <div className="flex h-[560px] items-center justify-center rounded-lg border text-sm text-muted-foreground">Loading map…</div>,
});
export type { MapPoint, MapViewProps } from "./map-view";
