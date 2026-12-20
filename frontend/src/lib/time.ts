// Times are shown in Taipei time, whatever offset the backend sends.
const TZ = "Asia/Taipei";

/** "09:40" */
export const fmtTime = (iso?: string | null) =>
  iso ? new Date(iso).toLocaleTimeString("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit" }) : "–";

/** "16 Dec, 09:40" */
export const fmtDateTime = (iso?: string | null) =>
  iso ? new Date(iso).toLocaleString("en-GB", { timeZone: TZ, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–";

/** A date ("2026-12-16") and a time ("09:40") as an ISO time in Taipei. */
export const tpeIso = (date: string, hhmm: string) => `${date}T${hhmm}:00+08:00`;

/** "2026-12-16" in Taipei. */
export const fmtDate = (iso?: string | null) => (iso ? new Date(iso).toLocaleDateString("en-CA", { timeZone: TZ }) : "–");

/** Same as fmtDate: the Taipei calendar day "2026-12-16" (for grouping). */
export const tpeDate = (iso: string) => fmtDate(iso);

/** "Mon 21 Dec" */
export const fmtDay = (iso?: string | null) =>
  iso ? new Date(iso).toLocaleDateString("en-GB", { timeZone: TZ, weekday: "short", day: "numeric", month: "short" }) : "–";

/** Booking time windows (team update 20 Dec): the same for every doctor. A slot or visit belongs to the
 *  afternoon when it starts at 13:30 or later (backend `window_of_start`). */
export const HALF_DAYS = { Morning: { from: "08:30", to: "12:00" }, Afternoon: { from: "13:30", to: "17:00" } } as const;
/** "Morning (08:30–12:00)" for the backend's "morning" / "afternoon". */
export const windowLabel = (w?: string | null) =>
  w === "morning" ? `Morning (${HALF_DAYS.Morning.from}–${HALF_DAYS.Morning.to})` : w === "afternoon" ? `Afternoon (${HALF_DAYS.Afternoon.from}–${HALF_DAYS.Afternoon.to})` : "";
export type HalfDay = keyof typeof HALF_DAYS;
/** Remote (video) visits can be booked across the whole clinic day. */
export const CLINIC_DAY = { from: "08:30", to: "17:00" } as const;
/** "Morning" or "Afternoon" for a time ("09:40") or an ISO time. */
export const halfDayOf = (t: string): HalfDay => ((t.includes("T") ? fmtTime(t) : t) < HALF_DAYS.Afternoon.from ? "Morning" : "Afternoon");
