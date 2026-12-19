"use client";
// Login (SY-002). Uses the team's demo accounts; every demo password is demo1234.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { Logo } from "@/components/layout/logo";
import { useAuth } from "@/components/layout/role-provider";
import { Button } from "@/components/ui/button";
import { HOME } from "@/lib/roles";

const DEMO = [
  { username: "admin", label: "Administrator (dispatcher)" },
  { username: "dr01", label: "Doctor" },
  { username: "pt01", label: "Patient" },
  { username: "crew01", label: "Crew" },
  { username: "custodian", label: "Records custodian" },
];

export default function LoginPage() {
  const { login } = useAuth();
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (u = username, p = password) => {
    setBusy(true);
    setError("");
    try {
      const s = await login(u, p);
      toast.success(`Welcome, ${s.username}`);
      router.replace(HOME[s.role]);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[var(--brand-primary-soft)] p-6">
      <div className="w-full max-w-sm space-y-6 rounded-2xl border bg-white p-8 shadow-sm">
        <div className="flex flex-col items-center gap-2 text-center">
          <Logo size={64} />
          <div className="text-2xl font-extrabold tracking-tight text-[var(--brand-primary)]">Ignis &amp; Terra Health</div>
          <p className="text-sm text-muted-foreground">Home care, hospital and remote care in one place</p>
        </div>

        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); submit(); }}>
          <label className="block space-y-1 text-sm">
            <span className="font-medium">Username</span>
            <input className="w-full rounded-md border px-3 py-2" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus />
          </label>
          <label className="block space-y-1 text-sm">
            <span className="font-medium">Password</span>
            <input type="password" className="w-full rounded-md border px-3 py-2" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          </label>
          {error && <p className="rounded-md bg-[var(--danger-bg)] px-3 py-2 text-sm text-[var(--danger)]">{error}</p>}
          <Button type="submit" className="h-10 w-full" disabled={busy || !username || !password}>{busy ? "Signing in…" : "Sign in"}</Button>
        </form>
        <p className="text-center text-sm">New patient? <Link href="/signup" className="font-medium text-[var(--brand-primary)] underline">Create an account</Link></p>

        <div className="space-y-2 border-t pt-4">
          <div className="text-xs font-medium text-muted-foreground">Demo accounts (synthetic data, password demo1234)</div>
          <div className="grid grid-cols-1 gap-1.5">
            {DEMO.map((d) => (
              <button key={d.username} type="button" disabled={busy}
                onClick={() => submit(d.username, "demo1234")}
                className="flex justify-between rounded-md border px-3 py-1.5 text-left text-sm hover:bg-[var(--brand-primary-soft)]">
                <span className="font-mono">{d.username}</span>
                <span className="text-muted-foreground">{d.label}</span>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
