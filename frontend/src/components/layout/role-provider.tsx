"use client";
// Who is signed in. Real mode: POST /api/auth/login (SY-002). Mock mode: the team's demo accounts.
import { createContext, useContext, useEffect, useState } from "react";
import * as api from "@/lib/api";
import { clearSession, readSession, saveSession, type Session } from "@/lib/session";
import type { Role } from "@/lib/types";

type Auth = {
  user: Session | null;
  ready: boolean; // false until the saved session has been read
  login: (username: string, password: string) => Promise<Session>;
  adopt: (s: Session) => void; // signed in by another route (sign-up)
  logout: () => void;
};

const AuthContext = createContext<Auth>({ user: null, ready: false, login: async () => { throw new Error("no provider"); }, adopt: () => {}, logout: () => {} });

export function RoleProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    // localStorage only exists in the browser, so read it after the first render.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setUser(readSession());
    setReady(true);
  }, []);

  const login = async (username: string, password: string) => {
    const s = await api.login(username, password);
    saveSession(s);
    setUser(s);
    return s;
  };
  const adopt = (s: Session) => { saveSession(s); setUser(s); };
  const logout = () => {
    api.logout().catch(() => {});
    clearSession();
    setUser(null);
  };

  return <AuthContext.Provider value={{ user, ready, login, adopt, logout }}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
/** Shortcut used by pages: the signed-in role (admin until someone signs in). */
export const useRole = (): { role: Role } => ({ role: useContext(AuthContext).user?.role ?? "admin" });
