"use client";
// D. Admin: all visits of a day, with the doctor, patrol car and crew of each one (ADM-001).
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { StatusBadge } from "@/components/status-badge";
import { apptStatus, isActive } from "@/components/appointment-card";
import { useSpecialtyName } from "@/lib/visit-extras";
import * as api from "@/lib/api";
import { CARE_TYPES, careLabel, isHomeVisit } from "@/lib/modality";
import type { AppointmentRead, AreaRead, Modality, PatientRead } from "@/lib/types";
import { BOOKING_HORIZON_END, DEMO_DATE, TODAY } from "@/mocks/data";
import { fmtTime, windowLabel } from "@/lib/time";

const hhmm = (iso: string) => fmtTime(iso);

export default function DayVisitsPage() {
  const [date, setDate] = useState(DEMO_DATE);
  const [type, setType] = useState<Modality | "">("");
  const [rows, setRows] = useState<AppointmentRead[]>([]);
  const [patients, setPatients] = useState<PatientRead[]>([]);
  const [areas, setAreas] = useState<AreaRead[]>([]);
  const [area, setArea] = useState<number | "">("");
  const dept = useSpecialtyName();

  useEffect(() => {
    api.listPatients().then((p) => setPatients(p.items)).catch(() => {});
  }, []);
  useEffect(() => {
    api.listDayVisits(date, area || undefined).then((p) => setRows(p.items)).catch((e) => toast.error(e.message));
  }, [date, area]);
  useEffect(() => { api.listAreas().then((p) => setAreas(p.items)).catch(() => {}); }, []);

  const shown = rows.filter((r) => !type || r.modality === type || (isHomeVisit(type) && isHomeVisit(r.modality)));
  const count = (m: Modality) => rows.filter((r) => (isHomeVisit(m) ? isHomeVisit(r.modality) : r.modality === m)).length;
  const name = (id: number) => patients.find((p) => p.patient_id === id)?.full_name ?? `Patient #${id}`;

  return (
    <div className="max-w-6xl space-y-5">
      <div>
        <h1 className="text-2xl font-semibold">Dashboard</h1>
        <p className="text-sm text-muted-foreground">All appointments and the schedule for the day (today by default).</p>
      </div>

      <div className="flex flex-wrap items-end gap-3 text-sm">
        <label className="space-y-1">
          <div className="font-medium">Date</div>
          <input type="date" min={TODAY} max={BOOKING_HORIZON_END} className="rounded-md border px-2 py-1.5" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label className="space-y-1">
          <div className="font-medium">Area</div>
          <select className="rounded-md border px-2 py-1.5" value={area} onChange={(e) => setArea(e.target.value ? Number(e.target.value) : "")}>
            <option value="">All areas</option>
            {areas.map((a) => <option key={a.area_id} value={a.area_id}>{a.area_name}</option>)}
          </select>
        </label>
        <label className="space-y-1">
          <div className="font-medium">Type of care</div>
          <select className="rounded-md border px-2 py-1.5" value={type} onChange={(e) => setType(e.target.value as Modality | "")}>
            <option value="">All</option>
            {CARE_TYPES.map((t) => <option key={t.value} value={t.value}>{t.icon} {t.label}</option>)}
          </select>
        </label>
      </div>

      <div className="grid grid-cols-4 gap-3">
        <div className="rounded-lg border p-3"><div className="text-2xl font-semibold">{rows.length}</div><div className="text-xs text-muted-foreground">visits</div></div>
        {CARE_TYPES.map((t) => (
          <div key={t.value} className="rounded-lg border p-3"><div className="text-2xl font-semibold">{count(t.value)}</div><div className="text-xs text-muted-foreground">{t.icon} {t.label}</div></div>
        ))}
      </div>

      <table className="w-full text-sm">
        <thead className="border-b text-left text-muted-foreground">
          <tr><th className="py-2">Time</th><th>Type</th><th>Patient</th><th>Doctor</th><th>Patrol car</th><th>Crew</th><th>Status</th></tr>
        </thead>
        <tbody>
          {shown.length === 0 && <tr><td colSpan={7} className="py-6 text-center text-muted-foreground">No visits.</td></tr>}
          {shown.map((r) => (
            <tr key={r.appointment_id} className="border-b align-top">
              <td className="py-2 font-medium">{r.time_window ? <>{windowLabel(r.time_window)}{r.queue_number ? ` · #${r.queue_number}` : ""}</> : `${hhmm(r.scheduled_start)}–${hhmm(r.scheduled_end)}`}</td>
              <td>
                {careLabel(r.modality)}
                {r.modality === "Remote" && r.video_link && isActive(r) && (
                  <a href={r.video_link} target="_blank" rel="noreferrer" className="block text-xs font-medium text-[var(--brand-primary)] underline">📹 Join video call</a>
                )}
              </td>
              <td>{name(r.patient_id)} <span className="text-xs text-muted-foreground">#{r.patient_id}</span></td>
              <td>{r.doctor.full_name} <span className="text-xs text-muted-foreground">{dept(r.doctor.specialty_code)}</span></td>
              <td>{r.patrol_car ? <>{r.patrol_car.plate_number} <StatusBadge value={r.patrol_car.status} /></> : <span className="text-muted-foreground">–</span>}</td>
              <td>{r.crew?.length ? r.crew.map((c) => <div key={c.crew_member_id}>{c.full_name} <span className="text-xs text-muted-foreground">{c.role}</span></div>) : <span className="text-muted-foreground">–</span>}</td>
              <td><StatusBadge value={apptStatus(r.status)} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
