import type { Role } from "./types";

export type NavItem = { href: string; label: string };

export const ROLES: { value: Role; label: string }[] = [
  { value: "admin", label: "Administrator (dispatcher)" },
  { value: "doctor", label: "Doctor" },
  { value: "patient", label: "Patient" },
  { value: "crew", label: "Crew" },
  { value: "custodian", label: "Records custodian" },
];

// Demo identities: which patient / doctor / car the role switcher pretends to be.
export const DEMO_IDENTITY = { patient_id: 1, doctor_id: 1, patrol_car_id: 1 } as const;

// Sidebar per role. Tier 1 pages first.
export const NAV: Record<Role, NavItem[]> = {
  admin: [
    { href: "/admin/visits", label: "Dashboard" },
    { href: "/admin/map", label: "Live map" },
    { href: "/admin/register", label: "Register patient" },
    { href: "/request", label: "Book for a patient" },
    { href: "/admin/dispatch", label: "Dispatch & reassign" },
    { href: "/admin/setup", label: "Setup & sync status" },
    { href: "/admin/accounts", label: "Staff accounts" },
    { href: "/graph", label: "Graph explorer" },
  ],
  doctor: [
    { href: "/doctor/home", label: "Today" },
    { href: "/doctor/patients", label: "Medical records" },
    { href: "/doctor/diagnose", label: "New medical record" },
    { href: "/doctor/schedule", label: "My schedule" },
    { href: "/doctor/notifications", label: "Notifications" },
  ],
  patient: [
    { href: "/patient/home", label: "My visits" },
    { href: "/request", label: "Book a visit" },
    { href: "/patient/records", label: "My records" },
    { href: "/patient/details", label: "My details" },
    { href: "/patient/notifications", label: "Notifications" },
  ],
  crew: [
    { href: "/crew/route", label: "My route" },
    { href: "/crew/notifications", label: "Notifications" },
  ],
  custodian: [{ href: "/custodian/expiring", label: "Expiring records" }],
};

export const HOME: Record<Role, string> = {
  admin: "/admin/visits",
  doctor: "/doctor/home",
  patient: "/patient/home",
  crew: "/crew/route",
  custodian: "/custodian/expiring",
};
