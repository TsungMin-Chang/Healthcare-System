// One colour language for every status in the app.
import { cn } from "@/lib/utils";

// Colours follow Juan's palette: success / warning / danger / info / primary / neutral.
const COLORS: Record<string, string> = {
  // patrol car status
  idle: "bg-[var(--success-bg)] text-[var(--success)]", en_route: "bg-[var(--info-bg)] text-[var(--info)]", on_visit: "bg-[var(--brand-primary-soft)] text-[var(--brand-primary)]", unavailable: "bg-[#EFEDE8] text-[#5C564D]",
  // urgency (1 critical, 2 urgent, 3 normal)
  "urgency-1": "bg-[var(--danger-bg)] text-[var(--danger)]", "urgency-2": "bg-[var(--warning-bg)] text-[var(--warning)]", "urgency-3": "bg-[var(--info-bg)] text-[var(--info)]",
  // records
  current: "bg-[var(--brand-primary-soft)] text-[var(--brand-primary)]", past: "bg-[#EFEDE8] text-[#5C564D]", unsigned: "bg-[var(--warning-bg)] text-[var(--warning)]", signed: "bg-[var(--success-bg)] text-[var(--success)]",
  ok: "bg-[var(--success-bg)] text-[var(--success)]", mismatch: "bg-[var(--danger-bg)] text-[var(--danger)]", missing: "bg-[var(--warning-bg)] text-[var(--warning)]", stale: "bg-[var(--warning-bg)] text-[var(--warning)]", expiring: "bg-[var(--warning-bg)] text-[var(--warning)]",
  // booking options
  as_requested: "bg-[var(--success-bg)] text-[var(--success)]", alternative: "bg-[var(--warning-bg)] text-[var(--warning)]",
  // appointments
  confirmed: "bg-[var(--success-bg)] text-[var(--success)]", requested: "bg-[var(--info-bg)] text-[var(--info)]", done: "bg-[#EFEDE8] text-[#5C564D]", cancelled: "bg-[#EFEDE8] text-[#5C564D]", rescheduled: "bg-[var(--warning-bg)] text-[var(--warning)]",
  // destruction requests
  pending: "bg-[var(--warning-bg)] text-[var(--warning)]", approved: "bg-[var(--success-bg)] text-[var(--success)]", rejected: "bg-[#EFEDE8] text-[#5C564D]",
};

export const CAR_COLORS: Record<string, string> = {
  idle: "#17763F", en_route: "#4F46B8", on_visit: "#0F6B63", unavailable: "#948D82",
};

export function StatusBadge({ value, label }: { value: string; label?: string }) {
  return (
    <span className={cn("inline-flex rounded-full px-2 py-0.5 text-xs font-medium", COLORS[value] ?? "bg-[#EFEDE8] text-[#5C564D]")}>
      {label ?? value.replaceAll("_", " ")}
    </span>
  );
}
