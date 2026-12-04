// One colour language for every status in the app.
import { cn } from "@/lib/utils";

const COLORS: Record<string, string> = {
  // patrol car status
  idle: "bg-emerald-100 text-emerald-800",
  en_route: "bg-sky-100 text-sky-800",
  on_visit: "bg-violet-100 text-violet-800",
  unavailable: "bg-neutral-200 text-neutral-600",
  // urgency (1 critical, 2 urgent, 3 normal)
  "urgency-1": "bg-red-100 text-red-800",
  "urgency-2": "bg-orange-100 text-orange-800",
  "urgency-3": "bg-neutral-100 text-neutral-700",
  // records
  current: "bg-sky-100 text-sky-800",
  past: "bg-neutral-100 text-neutral-600",
  unsigned: "bg-amber-100 text-amber-800",
  ok: "bg-emerald-100 text-emerald-800",
  mismatch: "bg-red-100 text-red-800",
  missing: "bg-red-100 text-red-800",
  stale: "bg-amber-100 text-amber-800",
  // booking options
  as_requested: "bg-emerald-100 text-emerald-800",
  alternative: "bg-amber-100 text-amber-800",
  // destruction requests
  pending: "bg-amber-100 text-amber-800",
  approved: "bg-emerald-100 text-emerald-800",
  rejected: "bg-neutral-200 text-neutral-600",
};

export const CAR_COLORS: Record<string, string> = {
  idle: "#059669", en_route: "#0284c7", on_visit: "#7c3aed", unavailable: "#737373",
};

export function StatusBadge({ value, label }: { value: string; label?: string }) {
  return (
    <span className={cn("inline-flex rounded-full px-2 py-0.5 text-xs font-medium", COLORS[value] ?? "bg-neutral-100")}>
      {label ?? value.replaceAll("_", " ")}
    </span>
  );
}
