"use client";
// Doctor dashboard: today's appointments with every detail (patient, service, place or video link, car, status).
import Link from "next/link";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { AppointmentCard } from "@/components/appointment-card";
import { diagnosesByAppointment, useSpecialtyName, type VisitDiagnosis } from "@/lib/visit-extras";
import { useAuth } from "@/components/layout/role-provider";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import type { AppointmentRead } from "@/lib/types";
import { fmtDay } from "@/lib/time";
import { DEMO_DATE } from "@/mocks/data";

export default function DoctorHome() {
  const { user } = useAuth();
  const doctorId = user?.doctor_id ?? 1;
  const [appts, setAppts] = useState<AppointmentRead[] | null>(null);
  const [names, setNames] = useState<Record<number, string>>({});
  const [diag, setDiag] = useState<Record<number, VisitDiagnosis>>({});
  const dept = useSpecialtyName();

  useEffect(() => {
    api.listAppointments({ date: DEMO_DATE, doctor_id: doctorId, limit: 200 })
      .then(async (p) => {
        const rows = p.items.sort((x, y) => x.scheduled_start.localeCompare(y.scheduled_start));
        setAppts(rows);
        const ids = [...new Set(rows.map((a) => a.patient_id))];
        const got = await Promise.all(ids.map((id) => api.getPatient(id).then((pt) => [id, pt.full_name] as const).catch(() => [id, `Patient #${id}`] as const)));
        setNames(Object.fromEntries(got));
        setDiag(await diagnosesByAppointment(ids));
      })
      .catch((e) => { setAppts([]); toast.error(`Couldn't load today's visits: ${(e as Error).message}`); });
  }, [doctorId]);

  const active = (appts ?? []).filter((a) => a.status !== "cancelled" && a.status !== "rescheduled");
  return (
    <div className="max-w-3xl space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">Today · {fmtDay(`${DEMO_DATE}T12:00:00+08:00`)}</h1>
        <span className="text-sm text-muted-foreground">{active.length} appointments</span>
        <Button className="ml-auto" variant="outline" render={<Link href="/doctor/schedule" />} nativeButton={false}>My schedule</Button>
      </div>
      {appts === null ? <p className="text-sm text-muted-foreground">Loading…</p>
        : appts.length === 0 ? <p className="text-sm text-muted-foreground">No appointments today.</p>
        : appts.map((a) => (
          <AppointmentCard key={a.appointment_id} a={a} who={`Patient ${names[a.patient_id] ?? `#${a.patient_id}`}`} department={dept(a.doctor.specialty_code)} diagnosis={diag[a.appointment_id]} showRecordStatus>
            <Button size="sm" variant="outline" render={<Link href={`/doctor/patients?patient=${a.patient_id}&appointment=${a.appointment_id}${diag[a.appointment_id] ? `&record=${diag[a.appointment_id].diagnosis_id}` : ""}`} />} nativeButton={false}>Open records</Button>
            {/* One diagnosis per visit: once written, there is nothing new to start. */}
            {!diag[a.appointment_id] && (a.status === "confirmed" || a.status === "requested") && (
              <Button size="sm" variant="outline" render={<Link href={`/doctor/diagnose?appointment=${a.appointment_id}`} />} nativeButton={false}>New medical record</Button>
            )}
          </AppointmentCard>
        ))}
    </div>
  );
}
