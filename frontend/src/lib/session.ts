// The logged-in user, kept in localStorage so a refresh keeps you signed in.
import type { Role } from "./types";

export type Session = {
  token: string;
  username: string;
  role: Role;
  patient_id: number | null;
  doctor_id: number | null;
  crew_member_id: number | null;
};

const KEY = "session";

export function readSession(): Session | null {
  if (typeof window === "undefined") return null;
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "null");
  } catch {
    return null;
  }
}
export const saveSession = (s: Session) => localStorage.setItem(KEY, JSON.stringify(s));
export const clearSession = () => localStorage.removeItem(KEY);
