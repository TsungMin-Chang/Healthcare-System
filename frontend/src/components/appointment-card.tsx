"use client";
// One appointment with every detail the patient or doctor needs (dashboards, story 23).
import { StatusBadge } from "@/components/status-badge";
import { HOSPITAL_ADDRESS, careLabel, isHomeVisit, isRemote } from "@/lib/modality";
import type { AppointmentRead } from "@/lib/types";
import { fmtDateTime, fmtDay, fmtTime } from "@/lib/time";
import type { VisitDiagnosis } from "@/lib/visit-extras";

export const isActive = (a: AppointmentRead) => a.status === "confirmed" || a.status === "requested";
/** Bookings are stored as "requested" and nobody confirms them, so both show as "confirmed". */
export const apptStatus = (s: string) => (s === "requested" ? "confirmed" : s);
/** "Dr. Wang" / "Wang" -> "Wang" (the card adds "Doctor" itself). */
export const plainName = (n: string) => n.replace(/^Dr\.?\s+/i, "");

export function AppointmentCard({
  a, who, showDate = false, department, diagnosis, children,
}: {
  a: AppointmentRead;
  who: string; // "Doctor …" for a patient, "Patient …" for a doctor
  showDate?: boolean;
  department?: string; // the doctor's department name, e.g. "General"
  diagnosis?: VisitDiagnosis; // the diagnosis written for this visit, if any
  children?: React.ReactNode; // buttons
}) {
  const place = isRemote(a.modality) ? null : a.modality === "Hospital" ? HOSPITAL_ADDRESS : a.location?.address;
  return (
    <div className={`rounded-lg border p-4 text-sm ${isActive(a) ? "" : "opacity-60"}`}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="text-base font-semibold">
          {showDate && <>{fmtDay(a.scheduled_start)} · </>}{fmtTime(a.scheduled_start)}–{fmtTime(a.scheduled_end)}
        </span>
        <StatusBadge value={apptStatus(a.status)} />
        <span className="text-muted-foreground">#{a.appointment_id}</span>
      </div>
      <div className="mt-2 grid gap-1 sm:grid-cols-2">
        <div><b>With</b> {who}</div>
        <div><b>Service</b> {careLabel(a.modality)}</div>
        {department && <div><b>Department</b> {department}</div>}
        {place && <div className="sm:col-span-2"><b>Where</b> {place}</div>}
        {isHomeVisit(a.modality) && a.patrol_car && <div><b>Car</b> 🚑 {a.patrol_car.plate_number}</div>}
        {isRemote(a.modality) && (
          <div className="sm:col-span-2">
            <b>Video</b>{" "}
            {!isActive(a)
              ? <span className="text-muted-foreground">– (visit {a.status})</span>
              : a.video_link
              ? <a href={a.video_link} target="_blank" rel="noreferrer" className="font-medium text-[var(--brand-primary)] underline">Join video call</a>
              : <span className="text-muted-foreground">link comes with the confirmation</span>}
          </div>
        )}
      </div>
      {diagnosis && (
        <div className={`mt-3 rounded-md px-3 py-1.5 ${diagnosis.is_signed ? "bg-[var(--success-bg)] text-[var(--success)]" : "bg-[var(--warning-bg)] text-[var(--warning)]"}`}>
          🩺 Diagnosis #{diagnosis.diagnosis_id} · {diagnosis.is_signed ? `✓ signed${diagnosis.signed_at ? ` ${fmtDateTime(diagnosis.signed_at)}` : ""}` : "written, not signed yet"}
        </div>
      )}
      {children && <div className="mt-3 flex flex-wrap gap-2">{children}</div>}
    </div>
  );
}
