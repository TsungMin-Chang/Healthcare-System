"use client";
// A car's route split into a morning and an afternoon block (SD-003 v3), with booked time vs planned arrival.
// Used by the admin map (shows patient names) and the crew page (shows addresses only, SY-002).
import type { RouteRead } from "@/lib/types";
import { fmtTime, halfDayOf } from "@/lib/time";

type Stop = RouteRead["stops"][number];

/** A stop with no visit and no emergency is the car's depot (where it starts or returns). */
export const isDepot = (s: Stop) => !s.appointment_id && !s.alert_id;
/** Visit numbers 1, 2, 3… in visiting order; the depot gets no number. Same numbers as on the map. */
export function stopNumbers(stops: Stop[]) {
  let n = 0;
  return stops.map((s) => (isDepot(s) ? null : ++n));
}

export function RouteBlocks({ route, trafficAppts, label, bookedAt, only }: {
  route: RouteRead;
  trafficAppts: number[];
  label: (s: Stop) => string;
  bookedAt: (s: Stop) => string | null; // the visit's time, e.g. "09:00" or "09:00–09:30"
  only?: "Morning" | "Afternoon"; // show one half-day only
}) {
  const nums = stopNumbers(route.stops);
  const rows = route.stops.map((s, i) => {
    const booked = bookedAt(s);
    return { s, n: nums[i], booked, morning: halfDayOf(booked ?? (s.eta ? fmtTime(s.eta) : "00:00")) === "Morning" };
  });
  const blocks = [
    { key: "Morning", title: "☀️ Morning", note: "visits before 13:30", rows: rows.filter((r) => r.morning) },
    { key: "Afternoon", title: "🌇 Afternoon", note: "starts from the last morning stop", rows: rows.filter((r) => !r.morning) },
  ].filter((b) => !only || b.key === only);
  return (
    <div className="space-y-3">
      {only && blocks[0].rows.length === 0 && <p className="text-xs text-muted-foreground">No stops in the {only.toLowerCase()}.</p>}
      {blocks.map((b) => b.rows.length > 0 && (
        <div key={b.title}>
          <div className="mb-1 text-xs font-semibold">{b.title} <span className="font-normal text-muted-foreground">· {b.note}</span></div>
          <ol className="space-y-1.5">
            {b.rows.map(({ s, n, booked }) => {
              const i = route.stops.indexOf(s);
              const eta = fmtTime(s.eta);
              const late = (s.delay_minutes ?? 0) > 0;
              const early = !late && booked && eta < booked;
              if (isDepot(s)) return (
                <li key={s.route_stop_id} className="flex justify-between gap-2 rounded-md bg-neutral-50 px-2 py-1 text-xs text-muted-foreground">
                  <span>🏠 Depot{i === 0 ? " · start" : " · back"}</span>
                  <span>{i === 0 ? "leaves" : "back"} {eta}</span>
                </li>
              );
              return (
                <li key={s.route_stop_id} className={`rounded-md border px-2 py-1.5 ${s.arrived_at ? "opacity-50" : ""}`}>
                  <div className="flex justify-between gap-2">
                    <span><b>{n}.</b> {label(s)}</span>
                    <span>{s.arrived_at ? "✓ done" : <>ETA <b>{eta}</b></>}</span>
                  </div>
                  <div className="flex justify-between gap-2 text-xs text-muted-foreground">
                    <span>visit {booked ?? "–"}</span>
                    {late ? (
                      <span className="text-[var(--warning)]">+{s.delay_minutes} min{s.appointment_id && trafficAppts.includes(s.appointment_id) ? " · traffic" : ""}</span>
                    ) : early ? (
                      <span className="text-[var(--info)]">early: no waiting in a block</span>
                    ) : (
                      <span className="text-[var(--success)]">on time</span>
                    )}
                  </div>
                  {!s.reachable && <div className="text-xs text-[var(--danger)]">Cannot be reached by road</div>}
                </li>
              );
            })}
          </ol>
        </div>
      ))}
      {(route.unreachable?.length ?? 0) > 0 && (
        <div className="text-xs text-[var(--danger)]">{route.unreachable!.length} stop(s) left out: no road connection.</div>
      )}
    </div>
  );
}
