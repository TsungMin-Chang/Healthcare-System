"use client";
// Compact booking list (GFR-007..GFR-010): one row per doctor per date and half-day,
// the best matches first, then at most 3 alternatives. "Book" opens a pop-up with that
// doctor's free 30-minute slots in that half-day. Used by booking and by Reschedule.
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { StatusBadge } from "@/components/status-badge";
import type { BookingOption, BookingOptionList } from "@/lib/types";
import { fmtDay, fmtTime, halfDayOf, tpeDate } from "@/lib/time";

export type OptionGroup = {
  key: string;
  doctor: BookingOption["doctor"];
  date: string; // YYYY-MM-DD, Taipei
  shift: "Morning" | "Afternoon";
  asRequested: boolean;
  previousDoctor: boolean;
  bestRank: number;
  options: BookingOption[]; // that half-day's free slots, earliest first
};

const shiftOf = (iso: string) => halfDayOf(iso);

/** Group slot-level options into doctor + date + half-day rows. */
export function groupOptions(options: BookingOption[], maxAlternatives = 3) {
  const groups = new Map<string, OptionGroup>();
  const now = Date.now();
  // Only times that haven't started yet (the backend's alternatives can include past slots).
  for (const o of options.filter((x) => new Date(x.slot.starts_at).getTime() > now)) {
    const date = tpeDate(o.slot.starts_at);
    const shift = shiftOf(o.slot.starts_at);
    const key = `${o.doctor.doctor_id}|${date}|${shift}`;
    const g = groups.get(key) ?? { key, doctor: o.doctor, date, shift, asRequested: false, previousDoctor: false, bestRank: o.rank, options: [] };
    g.options.push(o);
    g.asRequested ||= o.kind === "as_requested";
    g.previousDoctor ||= o.previous_doctor;
    g.bestRank = Math.min(g.bestRank, o.rank);
    groups.set(key, g);
  }
  const all = [...groups.values()].sort((a, b) => a.bestRank - b.bestRank);
  for (const g of all) g.options.sort((a, b) => a.slot.starts_at.localeCompare(b.slot.starts_at));
  const best = all.filter((g) => g.asRequested);
  const others = all.filter((g) => !g.asRequested).slice(0, maxAlternatives);
  return { best, others };
}

const range = (g: OptionGroup) => `${fmtTime(g.options[0].slot.starts_at)}–${fmtTime(g.options[g.options.length - 1].slot.ends_at)}`;

export function BookingOptionsList({
  result, onBook, taken = [], busy = false, showCar = false, onHover, confirmLabel = "Book", maxAlternatives = 3,
}: {
  result: BookingOptionList;
  onBook: (o: BookingOption) => Promise<boolean | void>; // true/undefined = done, close the pop-up
  taken?: string[];
  busy?: boolean;
  showCar?: boolean;
  onHover?: (optionId: string | null) => void;
  confirmLabel?: string;
  maxAlternatives?: number;
}) {
  const { best, others } = groupOptions(result.options, maxAlternatives);
  const [open, setOpen] = useState<OptionGroup | null>(null);
  const [pick, setPick] = useState<string | null>(null);

  const openGroup = (g: OptionGroup) => {
    setOpen(g);
    setPick(g.options.find((o) => !taken.includes(o.option_id))?.option_id ?? null);
  };
  const confirm = async () => {
    const o = open?.options.find((x) => x.option_id === pick);
    if (!o) return;
    const ok = await onBook(o);
    if (ok !== false) setOpen(null);
  };

  const row = (g: OptionGroup) => {
    const allTaken = g.options.every((o) => taken.includes(o.option_id));
    return (
      <li
        key={g.key}
        onMouseEnter={() => onHover?.(g.options[0].option_id)}
        onMouseLeave={() => onHover?.(null)}
        className={`flex flex-wrap items-center gap-x-4 gap-y-1 border-b py-2.5 ${allTaken ? "opacity-40" : ""}`}
      >
        <span title={g.asRequested ? "As requested" : "Other time"} className="w-5 text-center">{g.asRequested ? "✅" : "🕒"}</span>
        <span className="min-w-44">
          <b>{g.doctor.full_name}</b>
          <span className="block text-xs text-muted-foreground">{g.doctor.specialty_code}{g.previousDoctor && " · ⭐ seen you before"}</span>
        </span>
        <span className="min-w-28">{fmtDay(`${g.date}T12:00:00+08:00`)}</span>
        <span className="min-w-40">{g.shift === "Morning" ? "☀️" : "🌇"} {g.shift} {range(g)}</span>
        <span className="ml-auto">
          {allTaken ? <span className="text-xs text-[var(--danger)]">Just taken</span>
            : <Button size="sm" disabled={busy} onClick={() => openGroup(g)}>{confirmLabel}</Button>}
        </span>
      </li>
    );
  };

  const free = [...best, ...others].reduce((n, g) => n + g.options.length, 0);
  return (
    <div className="space-y-2 text-sm">
      {result.no_match_reason && <p className="text-[var(--danger)]">{result.no_match_reason}</p>}
      {best.length > 0 && <ul>{best.map(row)}</ul>}
      {others.length > 0 && (
        <>
          <div className="pt-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Other times</div>
          <ul>{others.map(row)}</ul>
        </>
      )}
      {best.length + others.length === 0 && !result.no_match_reason && <p className="text-muted-foreground">No free times found. Try another date or time.</p>}
      <p className="text-xs text-muted-foreground">
        {best.length + others.length} choices ({free} free 30-minute slots) · ✅ as requested · 🕒 other time
        {result.graph_may_be_stale && <> · <StatusBadge value="stale" label="graph may be out of date" /></>}
      </p>

      <Dialog open={!!open} onOpenChange={(o) => { if (!o) setOpen(null); }}>
        <DialogContent className="sm:max-w-md">
          {open && (
            <>
              <DialogHeader>
                <DialogTitle>{open.doctor.full_name}</DialogTitle>
                <DialogDescription>{fmtDay(`${open.date}T12:00:00+08:00`)} · {open.shift} · pick a 30-minute time</DialogDescription>
              </DialogHeader>
              <div className="grid grid-cols-2 gap-2">
                {open.options.map((o) => {
                  const isTaken = taken.includes(o.option_id);
                  return (
                    <button
                      key={o.option_id}
                      type="button"
                      disabled={isTaken}
                      onClick={() => setPick(o.option_id)}
                      className={`rounded-md border px-3 py-2 text-left ${pick === o.option_id ? "border-[var(--brand-primary)] bg-[var(--brand-primary-soft)] font-semibold" : "hover:bg-muted"} ${isTaken ? "line-through opacity-40" : ""}`}
                    >
                      {fmtTime(o.slot.starts_at)}–{fmtTime(o.slot.ends_at)}
                      {showCar && o.patrol_car && <span className="block text-xs font-normal text-muted-foreground">🚑 {o.patrol_car.plate_number}</span>}
                    </button>
                  );
                })}
              </div>
              <DialogFooter>
                <Button variant="outline" onClick={() => setOpen(null)}>Close</Button>
                <Button disabled={!pick || busy} onClick={confirm}>{busy ? "Saving…" : `Confirm ${pick ? fmtTime(open.options.find((o) => o.option_id === pick)!.slot.starts_at) : ""}`}</Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
