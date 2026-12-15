// The three types of care (v3): Hospital, Home visit, Remote.
// FR v4 (final): home visits are stored as "Offline". An emergency is an urgent home visit (triage level set).
import type { Modality } from "./types";

export const HOME_VISIT: Modality = "Offline";

export type CareType = { value: Modality; label: string; icon: string; patientHint: string; needsCar: boolean };

export const CARE_TYPES: CareType[] = [
  { value: "Hospital", label: "Hospital", icon: "🏥", patientHint: "You come to the hospital", needsCar: false },
  { value: HOME_VISIT, label: "Home visit", icon: "🚑", patientHint: "A doctor comes to your home in a patrol car", needsCar: true },
  { value: "Remote", label: "Remote (video)", icon: "📹", patientHint: "A video call from home", needsCar: false },
];

export const isHomeVisit = (m?: string | null) => m === "Offline";
export const isRemote = (m?: string | null) => m === "Remote";
export const isInPerson = (m?: string | null) => m === "Hospital" || isHomeVisit(m);

export function careLabel(m?: string | null) {
  if (isHomeVisit(m)) return "🚑 Home visit";
  if (m === "Hospital") return "🏥 Hospital";
  if (m === "Remote") return "📹 Remote";
  return m ?? "";
}

/** Dot colour on the records timeline. */
export function careColor(m?: string | null) {
  if (m === "Remote") return "var(--info)";
  if (m === "Hospital") return "var(--brand-accent)";
  return "var(--brand-primary)";
}

export const HOSPITAL_ADDRESS = "Ignis & Terra Hospital, No. 25, Lane 442, Sec. 1, Jingguo Rd., North Dist., Hsinchu";
