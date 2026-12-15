"use client";
// Small pieces shared by the real-time pages (dispatch, schedule, notifications).
import { useState } from "react";
import { toast } from "sonner";
import { MapPicker } from "@/components/map";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { StatusBadge } from "@/components/status-badge";
import { careLabel } from "@/lib/modality";
import { fmtTime, tpeIso } from "@/lib/time";
import type { ReassignmentProposal, TrafficEventType, UrgencyLevel } from "@/lib/types";
import { DEMO_DATE } from "@/mocks/data";

export const URGENCY: Record<UrgencyLevel, string> = { 1: "1 · critical", 2: "2 · urgent", 3: "3 · normal" };

export const UrgencyBadge = ({ level }: { level: UrgencyLevel }) => <StatusBadge value={`urgency-${level}`} label={URGENCY[level]} />;

/** RT-010: visits of a car with the other cars that could take them, best first. */
export function ReassignmentTable({ proposals, name, doctor, busy, onMove }: {
  proposals: ReassignmentProposal[];
  name: (patient_id: number) => string;
  doctor?: (doctor_id: number) => string;
  busy: boolean;
  onMove: (appointment_id: number, to_patrol_car_id: number, plate: string) => void;
}) {
  if (proposals.length === 0) return <p className="text-sm text-muted-foreground">No upcoming visits on this car.</p>;
  return (
    <table className="w-full text-sm">
      <thead className="border-b text-left text-muted-foreground">
        <tr><th className="py-2">Visit</th><th>Patient</th><th>Move to</th></tr>
      </thead>
      <tbody>
        {proposals.map((p) => (
          <tr key={p.appointment.appointment_id} className="border-b align-top">
            <td className="py-2">
              <b>{fmtTime(p.appointment.scheduled_start)}</b> <span className="text-muted-foreground">#{p.appointment.appointment_id}</span>
              <div className="text-xs text-muted-foreground">{careLabel(p.appointment.modality)}</div>
            </td>
            <td className="py-2">{name(p.appointment.patient_id)}</td>
            <td className="space-y-1 py-2">
              {p.reassignable ? (
                p.candidates.map((c) => (
                  <Button key={c.patrol_car.patrol_car_id} size="sm" variant={c.rank === 1 ? "default" : "outline"} disabled={busy}
                    onClick={() => onMove(p.appointment.appointment_id, c.patrol_car.patrol_car_id, c.patrol_car.plate_number)}>
                    🚑 {c.patrol_car.plate_number}{c.doctor_id && doctor ? ` · 🩺 ${doctor(c.doctor_id)}` : ""} · +{c.added_distance_km} km · +{Math.round(c.added_minutes)} min
                  </Button>
                ))
              ) : (
                <div className="rounded-md bg-[var(--danger-bg)] px-2 py-1 text-xs text-[var(--danger)]">
                  ✗ No car can take it. {p.not_reassignable_reason}
                  <div className="text-[var(--foreground)]">The patient was offered other times (RT-012).</div>
                </div>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** RT-002: crew or admin report a blocked or slow road. The backend re-plans routes on it (RT-003). */
export function RoadReport({ onSaved }: { onSaved?: () => void }) {
  const [open, setOpen] = useState(false);
  const [point, setPoint] = useState<[number, number] | null>(null);
  const [type, setType] = useState<TrafficEventType>("accident");
  const [blocked, setBlocked] = useState(true);
  const [until, setUntil] = useState("");
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    try {
      await api.reportTrafficEvent({
        event_type: type, is_blocked: blocked, cost_factor: blocked ? 1 : 2,
        geometry: { type: "Point", coordinates: point! }, ends_at: until ? tpeIso(DEMO_DATE, until) : null,
      });
      toast.success(blocked ? "Road marked blocked. Routes on it are being re-planned." : "Slow road reported.");
      setOpen(false); setPoint(null); setUntil("");
      onSaved?.();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  }

  if (!open) return <Button size="sm" variant="outline" onClick={() => setOpen(true)}>⛔ Report a road problem</Button>;
  const input = "rounded-md border px-2 py-1.5 text-sm";
  return (
    <section className="space-y-2 rounded-lg border border-[var(--warning)] p-3 text-sm">
      <div className="font-semibold">Report a road problem</div>
      <p className="text-xs text-muted-foreground">Click the road on the map. The nearest road segment is used.</p>
      <MapPicker value={point} onPick={(lon, lat) => setPoint([lon, lat])} height={220} />
      <div className="flex flex-wrap items-end gap-2">
        <label className="space-y-1"><div>What</div>
          <select className={input} value={type} onChange={(e) => setType(e.target.value as TrafficEventType)}>
            <option value="accident">Accident</option><option value="roadblock">Roadblock</option><option value="construction">Construction</option>
            <option value="congestion">Heavy traffic</option><option value="other">Other</option>
          </select>
        </label>
        <label className="flex items-center gap-1 pb-2"><input type="radio" checked={blocked} onChange={() => setBlocked(true)} /> Blocked</label>
        <label className="flex items-center gap-1 pb-2"><input type="radio" checked={!blocked} onChange={() => setBlocked(false)} /> Slow</label>
        <label className="space-y-1"><div>Expected end</div><input type="time" className={input} value={until} onChange={(e) => setUntil(e.target.value)} /></label>
      </div>
      <div className="flex gap-2">
        <Button size="sm" disabled={busy || !point} onClick={save}>{point ? "Save" : "Click the map first"}</Button>
        <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </section>
  );
}
