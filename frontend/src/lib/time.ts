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
