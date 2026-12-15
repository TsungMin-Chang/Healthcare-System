"use client";
// Notifications for patients, doctors and crew (RT-011, RT-012, RT-006 crew acknowledgement).
// A patient whose visit can't be kept answers here: accept the proposed time, choose another, or cancel.
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { useAuth } from "@/components/layout/role-provider";
import { UrgencyBadge } from "@/components/realtime-bits";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { fmtDateTime, fmtTime } from "@/lib/time";
import type { BookingOptionList, NotificationRead, UrgencyLevel } from "@/lib/types";

const err = (e: unknown) => toast.error((e as Error).message);
type P = Record<string, unknown> & {
  message?: string; reason?: string; needs_choice?: boolean; already_moved?: boolean;
  scheduled_start?: string; old_eta?: string; new_eta?: string; old_start?: string; new_start?: string | null;
  proposed_option?: { option_id: string; doctor_name: string; starts_at: string } | null;
  chosen_option?: { doctor_name: string; starts_at: string } | null;
  address?: string; urgency_level?: UrgencyLevel; dispatch_id?: number | null; starts_at?: string;
};

function title(n: NotificationRead, p: P) {
  switch (n.kind) {
    case "eta_change": return "🕑 Arrival time changed";
    case "doctor_unavailable": return p.reason === "urgent_case" ? "🩺 Your visit was moved" : "🩺 Your doctor can't make it";
    case "reassignment": return p.reason === "no_patrol_car" ? "🚑 No patrol car for your visit" : "🚑 Change of patrol car";
    case "dispatch": return "🚨 Emergency dispatch";
    case "urgent_assignment": return "🚨 Urgent case";
    case "pickup": return "🚐 Pickup";
    default: return "💬 Message";
  }
}

export function NotificationsList() {
  const { user } = useAuth();
  const isCrew = user?.role === "crew";
  const [items, setItems] = useState<NotificationRead[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [alts, setAlts] = useState<Record<number, BookingOptionList>>({});
  const [acked, setAcked] = useState<Record<number, string>>({}); // dispatch_id -> status
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const list = (await api.listNotifications()).items;
      setItems(list);
      if (isCrew) {
        const ids = [...new Set(list.map((n) => (n.payload as P).dispatch_id).filter((x): x is number => typeof x === "number"))];
        const st: Record<number, string> = {};
        await Promise.all(ids.map(async (id) => { const d = await api.getCrewDispatch(id).catch(() => null); if (d) st[id] = d.status; }));
        setAcked(st);
      }
    } catch (e) { err(e); } finally { setLoaded(true); }
  }, [isCrew]);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- load on open
  useEffect(() => { load(); }, [load]);

  async function act(f: () => Promise<unknown>, ok: string) {
    setBusy(true);
    try { await f(); toast.success(ok); await load(); } catch (e) { err(e); } finally { setBusy(false); }
  }
  const markRead = (n: NotificationRead) => act(() => api.updateNotification(n.notification_id, { read: true }), "Marked as read");
  const markAll = () => act(() => Promise.all(items.filter((n) => !n.read_at).map((n) => api.updateNotification(n.notification_id, { read: true }))), "All read");
  const accept = (n: NotificationRead) => act(() => api.updateNotification(n.notification_id, { response: "accepted" }), "New time accepted");
  const pick = (n: NotificationRead, option_id: string) => act(() => api.updateNotification(n.notification_id, { response: "accepted", selected_option_id: option_id }), "New time booked");
  const cancel = (n: NotificationRead) => {
    if (!window.confirm("Cancel this visit? You can send a new request later.")) return;
    act(() => api.updateNotification(n.notification_id, { response: "cancelled" }), "Visit cancelled");
  };
  const ack = (n: NotificationRead, dispatch_id: number) =>
    act(async () => { await api.updateDispatch(dispatch_id, "acknowledged"); await api.updateNotification(n.notification_id, { read: true }); }, "Acknowledged: the dispatcher can see you are on the way");
  async function showAlternatives(n: NotificationRead) {
    try { const a = await api.getAppointmentAlternatives(n.appointment_id!); setAlts((x) => ({ ...x, [n.notification_id]: a })); } catch (e) { err(e); }
  }

  const unread = items.filter((n) => !n.read_at).length;

  return (
    <div className="max-w-3xl space-y-4">
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-semibold">Notifications</h1>
        {unread > 0 && <StatusBadge value="urgency-1" label={`${unread} new`} />}
        {unread > 0 && <Button size="sm" variant="ghost" className="ml-auto" disabled={busy} onClick={markAll}>Mark all as read</Button>}
      </div>
      {loaded && items.length === 0 && (
        <p className="text-sm text-muted-foreground">Nothing yet. You will see a message here when a visit time, your doctor or your patrol car changes.</p>
      )}

      {items.map((n) => {
        const p = n.payload as P;
        const open = (n.kind === "doctor_unavailable" || n.kind === "reassignment") && p.needs_choice && !n.response;
        const options = alts[n.notification_id];
        const dispatchStatus = typeof p.dispatch_id === "number" ? acked[p.dispatch_id] : undefined;
        return (
          <article key={n.notification_id} className={`space-y-2 rounded-lg border p-4 text-sm ${n.read_at ? "" : "border-[var(--brand-primary)] shadow-sm"}`}>
            <div className="flex items-start justify-between gap-2">
              <div className="font-semibold">{!n.read_at && <span className="mr-1 inline-block h-2 w-2 rounded-full bg-[var(--brand-primary)]" />}{title(n, p)}</div>
              <span className="shrink-0 text-xs text-muted-foreground">{fmtDateTime(n.created_at)}</span>
            </div>
            {p.message && <p>{p.message}</p>}

            <div className="space-y-0.5 text-muted-foreground">
              {n.appointment_id && <div>Visit #{n.appointment_id}{p.scheduled_start && <> · booked {fmtDateTime(p.scheduled_start)}</>}</div>}
              {p.old_eta && <div>Car arrives <s>{fmtTime(p.old_eta)}</s> → <b className="text-[var(--foreground)]">{fmtTime(p.new_eta)}</b></div>}
              {p.old_start && <div>Time <s>{fmtDateTime(p.old_start)}</s> → <b className="text-[var(--foreground)]">{p.new_start ? fmtDateTime(p.new_start) : "cancelled"}</b></div>}
              {n.kind === "dispatch" && (
                <div className="flex flex-wrap items-center gap-2">
                  {p.urgency_level && <UrgencyBadge level={p.urgency_level} />}
                  {p.address && <span>📍 {p.address}</span>}
                  {p.starts_at && <span>· on scene ~{fmtTime(p.starts_at)}</span>}
                </div>
              )}
            </div>

            {/* RT-012: the patient decides */}
            {open && (
              <div className="space-y-2 rounded-md bg-[var(--warning-bg)] p-3">
                <div className="flex flex-wrap gap-2">
                  {p.already_moved ? (
                    p.new_start && <Button size="sm" disabled={busy} onClick={() => accept(n)}>✓ Keep the new time ({fmtDateTime(p.new_start)})</Button>
                  ) : p.proposed_option ? (
                    <Button size="sm" disabled={busy} onClick={() => accept(n)}>✓ Accept {p.proposed_option.doctor_name} at {fmtDateTime(p.proposed_option.starts_at)}</Button>
                  ) : null}
                  <Button size="sm" variant="outline" disabled={busy} onClick={() => showAlternatives(n)}>Choose another time</Button>
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => cancel(n)}>Cancel the visit</Button>
                </div>
                {options && (
                  <div className="space-y-1">
                    {options.options.length === 0 && <p>{options.no_match_reason ?? "No other times are free."}</p>}
                    {options.options.map((o) => (
                      <div key={o.option_id} className="flex items-center justify-between gap-2 rounded-md border bg-white px-2 py-1.5">
                        <span><b>{fmtDateTime(o.slot.starts_at)}</b> · {o.doctor.full_name}{o.previous_doctor && <span className="text-xs text-muted-foreground"> (your doctor)</span>}</span>
                        <Button size="sm" variant="outline" disabled={busy} onClick={() => pick(n, o.option_id)}>Pick</Button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
            {n.response && (
              <div className="rounded-md bg-neutral-50 px-3 py-2">
                {n.response === "cancelled" ? "✗ You cancelled this visit."
                  : n.response === "rejected" ? "You declined. The hospital will contact you."
                  : p.chosen_option ? <>✓ Booked: <b>{p.chosen_option.doctor_name}</b> at <b>{fmtDateTime(p.chosen_option.starts_at)}</b></>
                  : "✓ You kept the new time."}
              </div>
            )}

            <div className="flex gap-2">
              {n.kind === "dispatch" && typeof p.dispatch_id === "number" && (
                dispatchStatus === "acknowledged" || dispatchStatus === "completed"
                  ? <StatusBadge value="confirmed" label={`✓ ${dispatchStatus}`} />
                  : <Button size="sm" disabled={busy} onClick={() => ack(n, p.dispatch_id as number)}>Acknowledge, on our way</Button>
              )}
              {!n.read_at && !open && !(n.kind === "dispatch" && typeof p.dispatch_id === "number") && (
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => markRead(n)}>Mark as read</Button>
              )}
            </div>
          </article>
        );
      })}
    </div>
  );
}
