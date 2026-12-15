"use client";
// A car's route split into a morning and an afternoon block (SD-003 v3), with booked time vs planned arrival.
// Used by the admin map (shows patient names) and the crew page (shows addresses only, SY-002).
import type { RouteRead } from "@/lib/types";
import { fmtTime } from "@/lib/time";

type Stop = RouteRead["stops"][number];

export function RouteBlocks({ route, trafficAppts, label, bookedAt }: {
  route: RouteRead;
  trafficAppts: number[];
  label: (s: Stop) => string;
  bookedAt: (s: Stop) => string | null;
}) {
  const rows = route.stops.map((s) => {
    const booked = bookedAt(s);
    return { s, booked, morning: (booked ?? (s.eta ? fmtTime(s.eta) : "00:00")) < "12:00" };
  });
  const blocks = [
    { title: "☀️ Morning", note: "visits booked before 12:00", rows: rows.filter((r) => r.morning) },
    { title: "🌇 Afternoon", note: "starts from the last morning stop", rows: rows.filter((r) => !r.morning) },
  ];
  return (
    <div className="space-y-3">
      {blocks.map((b) => b.rows.length > 0 && (
        <div key={b.title}>
          <div className="mb-1 text-xs font-semibold">{b.title} <span className="font-normal text-muted-foreground">· {b.note}</span></div>
          <ol className="space-y-1.5">
            {b.rows.map(({ s, booked }) => {
              const eta = fmtTime(s.eta);
              const late = (s.delay_minutes ?? 0) > 0;
              const early = !late && booked && eta < booked;
              return (
                <li key={s.route_stop_id} className={`rounded-md border px-2 py-1.5 ${s.arrived_at ? "opacity-50" : ""}`}>
                  <div className="flex justify-between gap-2">
                    <span><b>{s.stop_seq}.</b> {label(s)}</span>
                    <span>{s.arrived_at ? "✓ done" : <>ETA <b>{eta}</b></>}</span>
                  </div>
                  <div className="flex justify-between gap-2 text-xs text-muted-foreground">
                    <span>booked {booked ?? "–"}</span>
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
