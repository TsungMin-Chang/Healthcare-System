"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { HOME, NAV, ROLES } from "@/lib/roles";
import { USE_MOCK } from "@/lib/api";
import type { Role } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useRole } from "./role-provider";

export function AppShell({ children }: { children: React.ReactNode }) {
  const { role, setRole } = useRole();
  const pathname = usePathname();
  const router = useRouter();

  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex h-14 items-center gap-4 border-b bg-white px-4">
        <Link href={HOME[role]} className="font-semibold">🚑 Home-Care Healthcare System</Link>
        {USE_MOCK && <span className="rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-800">mock data</span>}
        <div className="ml-auto flex items-center gap-2 text-sm">
          <span className="text-muted-foreground">Viewing as</span>
          <select
            className="rounded-md border px-2 py-1"
            value={role}
            onChange={(e) => {
              const r = e.target.value as Role;
              setRole(r);
              router.push(HOME[r]);
            }}
          >
            {ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
          </select>
        </div>
      </header>
      <div className="flex flex-1">
        <nav className="w-56 shrink-0 border-r bg-neutral-50 p-3">
          <ul className="space-y-1">
            {NAV[role].map((item) => (
              <li key={item.href}>
                <Link
                  href={item.href}
                  className={cn(
                    "block rounded-md px-3 py-2 text-sm hover:bg-neutral-200",
                    pathname.startsWith(item.href) && "bg-neutral-900 text-white hover:bg-neutral-900",
                  )}
                >
                  {item.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <main className="flex-1 overflow-auto p-6">{children}</main>
      </div>
    </div>
  );
}
