"use client";
// Small pieces shared by the real-time pages (dispatch, schedule, notifications).
import { Button } from "@/components/ui/button";
import { StatusBadge } from "@/components/status-badge";
import { careLabel } from "@/lib/modality";
import { fmtTime } from "@/lib/time";
import type { ReassignmentProposal, UrgencyLevel } from "@/lib/types";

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
