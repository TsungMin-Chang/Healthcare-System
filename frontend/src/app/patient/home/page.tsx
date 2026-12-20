"use client";
// Patient dashboard: today's and upcoming visits with every detail, and Cancel / Reschedule (story 23, PAT-002, GFR-010).
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { AppointmentCard, isActive, plainName } from "@/components/appointment-card";
import { diagnosesByAppointment, useSpecialtyName, type VisitDiagnosis } from "@/lib/visit-extras";
import { BookingOptionsList } from "@/components/booking-options";
import { useAuth } from "@/components/layout/role-provider";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import type { AppointmentRead, BookingOption, BookingOptionList } from "@/lib/types";
import { fmtDay, fmtTime, tpeDate } from "@/lib/time";
import { DEMO_DATE } from "@/mocks/data";

export default function PatientHome() {
  const { user } = useAuth();
  const patientId = user?.patient_id ?? 1;
  const [appts, setAppts] = useState<AppointmentRead[] | null>(null);
  const [cancelling, setCancelling] = useState<AppointmentRead | null>(null);
  const [moving, setMoving] = useState<AppointmentRead | null>(null);
  const [alts, setAlts] = useState<BookingOptionList | null>(null);
  const [taken, setTaken] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const dept = useSpecialtyName();
  const [diag, setDiag] = useState<Record<number, VisitDiagnosis>>({});
  useEffect(() => { diagnosesByAppointment([patientId]).then(setDiag).catch(() => {}); }, [patientId]);

  const load = useCallback(() => {
    api.listAppointments({ patient_id: patientId, limit: 200 })
      .then((p) => setAppts(p.items
        .filter((a) => tpeDate(a.scheduled_end) >= DEMO_DATE)
        .sort((x, y) => x.scheduled_start.localeCompare(y.scheduled_start))))
      .catch((e) => { setAppts([]); toast.error(`Couldn't load your visits: ${(e as Error).message}`); });
  }, [patientId]);
  useEffect(load, [load]);

  const cancel = async () => {
    if (!cancelling) return;
    setBusy(true);
    try {
      await api.updateAppointment(cancelling.appointment_id, { status: "cancelled" });
      toast.success("Visit cancelled");
      setCancelling(null);
      load();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };

  const openReschedule = (a: AppointmentRead) => {
    setMoving(a); setAlts(null); setTaken([]);
    api.getAppointmentAlternatives(a.appointment_id).then(setAlts).catch((e) => {
      toast.error(`Couldn't find other times: ${(e as Error).message}`);
      setMoving(null);
    });
  };
  const reschedule = async (o: BookingOption): Promise<boolean> => {
    if (!moving) return false;
    setBusy(true);
    try {
      const fresh = await api.updateAppointment(moving.appointment_id, {
        slot_id: o.slot.slot_id, doctor_id: o.doctor.doctor_id, patrol_car_id: o.patrol_car?.patrol_car_id ?? null,
      });
      toast.success(`Moved to ${fmtDay(fresh.scheduled_start)} ${fmtTime(fresh.scheduled_start)}`);
      setMoving(null);
      load();
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setTaken((t) => [...t, o.option_id]);
        toast.error("Someone just took that time. Please pick another.");
      } else toast.error((e as Error).message);
      return false;
    } finally { setBusy(false); }
  };

  const today = (appts ?? []).filter((a) => tpeDate(a.scheduled_start) === DEMO_DATE);
  const later = (appts ?? []).filter((a) => tpeDate(a.scheduled_start) > DEMO_DATE);
  const card = (a: AppointmentRead, showDate: boolean) => (
    <AppointmentCard key={a.appointment_id} a={a} who={`Doctor ${plainName(a.doctor.full_name)}`} showDate={showDate} department={dept(a.doctor.specialty_code)} diagnosis={diag[a.appointment_id]} showRecordStatus>
      {isActive(a) && new Date(a.scheduled_start) > new Date() && (
        <>
          <Button size="sm" variant="outline" onClick={() => openReschedule(a)}>🔁 Reschedule</Button>
          <Button size="sm" variant="outline" className="text-[var(--danger)]" onClick={() => setCancelling(a)}>✕ Cancel</Button>
        </>
      )}
    </AppointmentCard>
  );

  return (
    <div className="max-w-3xl space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">My visits</h1>
        <Button className="ml-auto" render={<Link href="/request" />} nativeButton={false}>＋ Book a visit</Button>
      </div>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Today · {fmtDay(`${DEMO_DATE}T12:00:00+08:00`)}</h2>
        {appts === null ? <p className="text-sm text-muted-foreground">Loading…</p>
          : today.length ? today.map((a) => card(a, false)) : <p className="text-sm text-muted-foreground">No visits today.</p>}
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Upcoming</h2>
        {appts === null ? null : later.length ? later.map((a) => card(a, true)) : <p className="text-sm text-muted-foreground">No upcoming visits. Book one with ＋ Book a visit.</p>}
      </section>

      {/* Cancel: confirm first */}
      <Dialog open={!!cancelling} onOpenChange={(o) => { if (!o) setCancelling(null); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Cancel this visit?</DialogTitle>
            <DialogDescription>
              {cancelling && <>{fmtDay(cancelling.scheduled_start)} {fmtTime(cancelling.scheduled_start)} with {cancelling.doctor.full_name}. This can&apos;t be undone; you can book a new visit any time.</>}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setCancelling(null)}>Keep it</Button>
            <Button className="bg-[var(--danger)] hover:bg-[var(--danger)]" disabled={busy} onClick={cancel}>{busy ? "Cancelling…" : "Yes, cancel"}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Reschedule: the same compact list as booking */}
      <Dialog open={!!moving} onOpenChange={(o) => { if (!o) setMoving(null); }}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>Choose another time</DialogTitle>
            <DialogDescription>
              {moving && <>Now: {fmtDay(moving.scheduled_start)} {fmtTime(moving.scheduled_start)} with {moving.doctor.full_name}. Your current visit stays until you confirm a new time.</>}
            </DialogDescription>
          </DialogHeader>
          {alts ? <BookingOptionsList result={alts} onBook={reschedule} taken={taken} busy={busy} confirmLabel="Choose" maxAlternatives={6} />
            : <p className="text-sm text-muted-foreground">Finding other times…</p>}
        </DialogContent>
      </Dialog>
    </div>
  );
}
