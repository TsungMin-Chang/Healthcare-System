"use client";
// Demo "login": a role switcher instead of real authentication.
import { createContext, useContext, useEffect, useState } from "react";
import type { Role } from "@/lib/types";

const RoleContext = createContext<{ role: Role; setRole: (r: Role) => void }>({ role: "admin", setRole: () => {} });

export function RoleProvider({ children }: { children: React.ReactNode }) {
  const [role, setRoleState] = useState<Role>("admin");
  useEffect(() => {
    const saved = localStorage.getItem("role") as Role | null;
    // Read the saved role after the first render (localStorage only exists in the browser).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (saved) setRoleState(saved);
  }, []);
  const setRole = (r: Role) => {
    localStorage.setItem("role", r);
    setRoleState(r);
  };
  return <RoleContext.Provider value={{ role, setRole }}>{children}</RoleContext.Provider>;
}

export const useRole = () => useContext(RoleContext);
