"use client";
// Doctor dashboard: today's visits in a Morning and an Afternoon section (time windows, team update 20 Dec),
// each with its "Now serving" number, in the backend's queue order. Each card: patient, department, place
// or video link, car, queue number and the visit's medical record. Reloads when the doctor comes back to
// the tab (e.g. after signing), so "Now serving" moves on.
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { AppointmentCard } from "@/components/appointment-card";
import { diagnosesByAppointment, useSpecialtyName, type VisitDiagnosis } from "@/lib/visit-extras";
import { useAuth } from "@/components/layout/role-provider";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import type { AppointmentRead } from "@/lib/types";
import { fmtDay, halfDayOf, windowLabel } from "@/lib/time";
import { DEMO_DATE } from "@/mocks/data";

const SECTIONS = [
  { key: "morning", title: "☀️ " + windowLabel("morning") },
  { key: "afternoon", title: "🌇 " + windowLabel("afternoon") },
  { key: "other", title: "Other (urgent visits outside the windows)" },
] as const;

/** Which section a visit goes in: its window; `null` (new backend) = urgent visit outside both windows;
 *  missing (old backend) = by its start time. */
const sectionOf = (a: AppointmentRead) =>
  a.time_window ? a.time_window : a.time_window === null ? "other" : halfDayOf(a.scheduled_start) === "Morning" ? "morning" : "afternoon";

export default function DoctorHome() {
  const { user } = useAuth();
  const doctorId = user?.doctor_id ?? 1;
  const [appts, setAppts] = useState<AppointmentRead[] | null>(null);
  const [names, setNames] = useState<Record<number, string>>({});
  const [diag, setDiag] = useState<Record<number, VisitDiagnosis>>({});
  const dept = useSpecialtyName();

  const load = useCallback(() => {
    // The backend returns the list in queue order (morning first, then by queue number): keep it.
    api.listAppointments({ date: DEMO_DATE, doctor_id: doctorId, limit: 200 })
      .then(async (p) => {
        const rows = p.items.some((a) => a.queue_number != null) ? p.items
          : [...p.items].sort((x, y) => x.scheduled_start.localeCompare(y.scheduled_start)); // old data: by time
        setAppts(rows);
        const ids = [...new Set(rows.map((a) => a.patient_id))];
        const got = await Promise.all(ids.map((id) => api.getPatient(id).then((pt) => [id, pt.full_name] as const).catch(() => [id, `Patient #${id}`] as const)));
        setNames(Object.fromEntries(got));
        setDiag(await diagnosesByAppointment(ids));
      })
      .catch((e) => { setAppts([]); toast.error(`Couldn't load today's visits: ${(e as Error).message}`); });
  }, [doctorId]);
  useEffect(() => {
    load();
    const onBack = () => { if (document.visibilityState === "visible") load(); };
    document.addEventListener("visibilitychange", onBack);
    return () => document.removeEventListener("visibilitychange", onBack);
  }, [load]);

  const isLive = (a: AppointmentRead) => a.status !== "cancelled" && a.status !== "rescheduled";
  const active = (appts ?? []).filter(isLive);
  const card = (a: AppointmentRead) => {
    const record = diag[a.appointment_id];
    const written = !!record || !!a.has_diagnosis;
    return (
      <AppointmentCard key={a.appointment_id} a={a} who={`Patient ${names[a.patient_id] ?? `#${a.patient_id}`}`} department={dept(a.doctor.specialty_code)} diagnosis={record} showRecordStatus>
        {/* Cancelled and rescheduled visits stay on the page, greyed out, with nothing to click. */}
        {isLive(a) && (
          <>
            <Button size="sm" variant="outline" render={<Link href={`/doctor/patients?patient=${a.patient_id}&appointment=${a.appointment_id}${record ? `&record=${record.diagnosis_id}` : ""}`} />} nativeButton={false}>Open records</Button>
            {/* One medical record per visit: once written, there is nothing new to start. */}
            {!written && (a.status === "confirmed" || a.status === "requested") && (
              <Button size="sm" variant="outline" render={<Link href={`/doctor/diagnose?appointment=${a.appointment_id}`} />} nativeButton={false}>New medical record</Button>
            )}
          </>
        )}
      </AppointmentCard>
    );
  };

  return (
    <div className="max-w-3xl space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">Today · {fmtDay(`${DEMO_DATE}T12:00:00+08:00`)}</h1>
        <span className="text-sm text-muted-foreground">{active.length} appointments</span>
        <Button className="ml-auto" variant="outline" render={<Link href="/doctor/schedule" />} nativeButton={false}>My schedule</Button>
      </div>
      {appts === null ? <p className="text-sm text-muted-foreground">Loading…</p>
        : appts.length === 0 ? <p className="text-sm text-muted-foreground">No appointments today.</p>
        : SECTIONS.map((sec) => {
          const rows = appts.filter((a) => sectionOf(a) === sec.key);
          if (!rows.length) return null;
          const serving = rows.find((a) => isLive(a) && a.now_serving)?.now_serving;
          return (
            <section key={sec.key} className="space-y-3">
              <div className="flex flex-wrap items-center gap-3">
                <h2 className="text-lg font-semibold">{sec.title}</h2>
                {serving ? <span className="rounded-lg bg-[var(--brand-primary)] px-3 py-1 text-sm font-semibold text-white">Now serving #{serving}</span> : null}
              </div>
              {rows.map(card)}
            </section>
          );
        })}
    </div>
  );
}
