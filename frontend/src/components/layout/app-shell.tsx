"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { HOME, NAV, ROLES } from "@/lib/roles";
import * as api from "@/lib/api";
import { USE_MOCK } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { NoticeGate } from "@/components/privacy-notice";
import { Logo, Wordmark } from "./logo";
import { useAuth } from "./role-provider";

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, ready, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const onLogin = pathname === "/login" || pathname === "/signup"; // public pages
  const [unread, setUnread] = useState(0);
  // Top bar: the signed-in person's name, id and role.
  const [who, setWho] = useState<{ name: string; id: string } | null>(null);
  useEffect(() => {
    if (!user) return;
    const fallback = { name: user.username, id: "" };
    const load = async () => {
      try {
        if (user.role === "patient" && user.patient_id) return { name: (await api.getPatient(user.patient_id)).full_name, id: `Patient #${user.patient_id}` };
        if (user.role === "doctor" && user.doctor_id) return { name: (await api.getDoctor(user.doctor_id)).full_name, id: `Doctor #${user.doctor_id}` };
        if (user.role === "crew" && user.crew_member_id) {
          const name = await api.getCrewMember(user.crew_member_id).then((c) => c.full_name).catch(() => user.username);
          return { name, id: `Crew #${user.crew_member_id}` };
        }
        const me = await api.getMe();
        return { name: user.username, id: `User #${me.user_id}` };
      } catch { return fallback; }
    };
    let live = true;
    load().then((w) => { if (live) setWho(w); });
    return () => { live = false; };
  }, [user]);
  const hasInbox = !!user && user.role !== "admin" && user.role !== "custodian";

  // Unread notifications next to the menu item: on every page change and every 30 s.
  useEffect(() => {
    if (!hasInbox) return;
    const check = () => api.listNotifications(true).then((p) => setUnread(p.total)).catch(() => {});
    check();
    const t = setInterval(check, 30_000);
    return () => clearInterval(t);
  }, [hasInbox, pathname]);

  // Not signed in → login page.
  useEffect(() => {
    if (ready && !user && !onLogin) router.replace("/login");
  }, [ready, user, onLogin, router]);

  if (onLogin) return <>{children}</>;
  if (!ready || !user) return null;

  const roleLabel = ROLES.find((r) => r.value === user.role)?.label ?? user.role;

  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex h-14 items-center gap-3 border-b bg-white px-4">
        <Link href={HOME[user.role]} className="flex items-center gap-2">
          <Logo size={30} />
          <Wordmark />
        </Link>
        {USE_MOCK && <span className="rounded bg-[var(--warning-bg)] px-2 py-0.5 text-xs text-[var(--warning)]">mock data</span>}
        <div className="ml-auto flex items-center gap-3 text-sm">
          <span className="text-right leading-tight">
            <b>{who?.name ?? user.username}</b>
            <span className="block text-xs text-muted-foreground">{roleLabel}{who?.id ? ` · ${who.id}` : ""} · {user.username}</span>
          </span>
          <Button size="sm" variant="outline" onClick={() => { logout(); router.replace("/login"); }}>Log out</Button>
        </div>
      </header>
      <div className="flex flex-1">
        <nav className="w-56 shrink-0 border-r bg-[var(--sidebar)] p-3">
          <ul className="space-y-1">
            {NAV[user.role].map((item) => (
              <li key={item.href}>
                <Link
                  href={item.href}
                  className={cn(
                    "block rounded-md px-3 py-2 text-sm hover:bg-[var(--brand-primary-soft)]",
                    pathname.startsWith(item.href) && "bg-[var(--brand-primary)] text-white hover:bg-[var(--brand-primary)]",
                  )}
                >
                  {item.label}
                  {item.href.endsWith("/notifications") && hasInbox && unread > 0 && (
                    <span className="ml-2 rounded-full bg-[var(--danger)] px-1.5 text-xs text-white">{unread}</span>
                  )}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <main className="flex-1 overflow-auto p-6">{children}</main>
        <NoticeGate />
      </div>
    </div>
  );
}
