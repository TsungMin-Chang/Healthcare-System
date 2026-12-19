"use client";
// "Create an account" (PAT-001): a patient signs up by themselves. POST /api/auth/sign-up.
// 1. Read the newest privacy notice to the end and accept it (DM-008). 2. Fill in the details.
// The backend stores patient, notice acknowledgement, home and login in one go, and signs them in.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Logo } from "@/components/layout/logo";
import { useAuth } from "@/components/layout/role-provider";
import { MapPicker } from "@/components/map";
import { NoticeText, ackKey, latestNotice } from "@/components/privacy-notice";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import type { PrivacyNoticeRead } from "@/lib/types";
import { TODAY } from "@/mocks/data";

const input = "w-full rounded-md border px-2 py-1.5 text-sm";
const age = (birth: string) => (birth ? Math.floor((Date.now() - new Date(birth).getTime()) / (365.25 * 24 * 3600 * 1000)) : NaN);
const empty = {
  full_name: "", birth_date: "", phone: "", email: "", emergency_contact_name: "", emergency_contact_phone: "",
  guardian_name: "", guardian_phone: "", address: "", username: "", password: "", password2: "",
};
type Field = keyof typeof empty;

export default function SignUpPage() {
  const { adopt } = useAuth();
  const router = useRouter();
  const [notice, setNotice] = useState<PrivacyNoticeRead | null>(null);
  const [read, setRead] = useState(false);
  const [accepted, setAccepted] = useState(false);
  const [f, setF] = useState(empty);
  const [point, setPoint] = useState<[number, number] | null>(null);
  const [errors, setErrors] = useState<Partial<Record<Field | "map", string>>>({});
  const [busy, setBusy] = useState(false);

  const loadNotice = () => api.listPrivacyNotices().then((n) => setNotice(latestNotice(n))).catch((e) => toast.error((e as Error).message));
  useEffect(() => { loadNotice(); }, []);

  const set = (k: Field) => (e: React.ChangeEvent<HTMLInputElement>) => { setF({ ...f, [k]: e.target.value }); setErrors({ ...errors, [k]: undefined }); };
  const minor = age(f.birth_date) < 18;
  const missing = [
    !f.full_name.trim() && "full name",
    !f.birth_date && "birth date",
    f.birth_date > TODAY && "a birth date that isn't in the future",
    !f.phone.trim() && "phone",
    !/^\S+@\S+\.\S+$/.test(f.email.trim()) && "a valid email",
    !f.emergency_contact_name.trim() && "emergency contact",
    !f.emergency_contact_phone.trim() && "emergency contact phone",
    minor && !f.guardian_name.trim() && "guardian (you are under 18)",
    minor && !f.guardian_phone.trim() && "guardian phone",
    !f.address.trim() && "home address",
    f.username.trim().length < 3 && "a username (3+ characters)",
    f.password.length < 8 && "a password (8+ characters)",
    f.password !== f.password2 && "the same password twice",
  ].filter(Boolean) as string[];

  const submit = async () => {
    if (!notice) return;
    setBusy(true);
    setErrors({});
    const username = f.username.trim();
    try {
      const s = await api.signUp({
        username, password: f.password, full_name: f.full_name.trim(), birth_date: f.birth_date,
        phone: f.phone.trim(), email: f.email.trim(),
        emergency_contact_name: f.emergency_contact_name.trim(), emergency_contact_phone: f.emergency_contact_phone.trim(),
        guardian_name: f.guardian_name.trim() || null, guardian_phone: f.guardian_phone.trim() || null,
        privacy_notice_version: notice.notice_version,
        // Without a map point the backend finds the point from the address.
        home_location: { address: f.address.trim(), location_type: "home", geometry: point ? { type: "Point", coordinates: point } : null },
      });
      localStorage.setItem(ackKey(s.username, notice.notice_version), new Date().toISOString()); // no pop-up: just accepted
      adopt(s);
      toast.success(`Welcome, ${f.full_name.trim()}! Your account is ready.`);
      router.replace("/patient/home");
    } catch (e) {
      const code = e instanceof ApiError ? e.code : undefined;
      if (code === "username_taken") setErrors({ username: "That username is taken. Please choose another." });
      else if (code === "privacy_notice_outdated") {
        toast.error("The privacy notice was just updated. Please read the new one and accept it again.");
        setAccepted(false); setRead(false); await loadNotice();
        window.scrollTo({ top: 0, behavior: "smooth" });
      } else if (code === "geocoding_failed") setErrors({ map: "We couldn't find that address. Please click your home on the map below." });
      else toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const req = <span className="text-[var(--danger)]">*</span>;
  const err = (k: Field | "map") => errors[k] && <span className="text-xs text-[var(--danger)]">{errors[k]}</span>;

  return (
    <div className="min-h-screen bg-[var(--brand-primary-soft)] p-6">
      <div className="mx-auto max-w-2xl space-y-5 rounded-2xl border bg-white p-8 shadow-sm">
        <div className="flex items-center gap-3">
          <Logo size={44} />
          <div>
            <h1 className="text-2xl font-semibold">Create an account</h1>
            <p className="text-sm text-muted-foreground">For patients of Ignis &amp; Terra Health. Already have one? <Link href="/login" className="underline">Sign in</Link></p>
          </div>
        </div>

        {/* Step 1: privacy notice (DM-008) */}
        <section className="space-y-3 rounded-lg border p-4">
          <h2 className="font-medium">1. Privacy notice {accepted && <span className="font-normal text-[var(--success)]">· ✓ accepted</span>}</h2>
          {accepted ? (
            <p className="text-sm text-muted-foreground">You have read and accepted the privacy notice.{" "}
              <button type="button" className="underline" onClick={() => setAccepted(false)}>Show it again</button></p>
          ) : notice ? (
            <>
              <p className="text-sm text-muted-foreground">Please read how we use your data, to the end.</p>
              <NoticeText notice={notice} onRead={() => setRead(true)} />
              <div className="flex items-center gap-3">
                <Button disabled={!read} onClick={() => setAccepted(true)}>I have read it and accept</Button>
                {!read && <span className="text-xs text-muted-foreground">Scroll to the end to enable this.</span>}
              </div>
            </>
          ) : <p className="text-sm text-muted-foreground">Loading…</p>}
        </section>

        {/* Step 2: details, only after the notice */}
        <fieldset disabled={!accepted} className={`space-y-4 rounded-lg border p-4 ${accepted ? "" : "opacity-50"}`}>
          <h2 className="font-medium">2. Your details {!accepted && <span className="text-sm font-normal text-muted-foreground">· accept the notice first</span>} <span className="text-sm font-normal text-muted-foreground">· {req} required</span></h2>
          <div className="grid grid-cols-2 gap-3 text-sm">
            <label className="space-y-1"><span>Full name {req}</span><input className={input} value={f.full_name} onChange={set("full_name")} /></label>
            <label className="space-y-1"><span>Birth date {req}</span><input type="date" max={TODAY} className={input} value={f.birth_date} onChange={set("birth_date")} /></label>
            <label className="space-y-1"><span>Phone {req}</span><input className={input} value={f.phone} onChange={set("phone")} /></label>
            <label className="space-y-1"><span>Email {req}</span><input type="email" className={input} value={f.email} onChange={set("email")} /></label>
            <label className="space-y-1"><span>Emergency contact {req}</span><input className={input} value={f.emergency_contact_name} onChange={set("emergency_contact_name")} /></label>
            <label className="space-y-1"><span>Emergency contact phone {req}</span><input className={input} value={f.emergency_contact_phone} onChange={set("emergency_contact_phone")} /></label>
            {minor && (
              <>
                <label className="space-y-1"><span>Guardian {req}</span><input className={input} value={f.guardian_name} onChange={set("guardian_name")} /></label>
                <label className="space-y-1"><span>Guardian phone {req}</span><input className={input} value={f.guardian_phone} onChange={set("guardian_phone")} /></label>
                <p className="col-span-2 text-xs text-[var(--warning)]">You are under 18, so a guardian is needed.</p>
              </>
            )}
          </div>

          <div className="space-y-2 text-sm">
            <span className="font-medium">Home address {req}</span>
            <input className={input} value={f.address} onChange={set("address")} />
            <p className="text-xs text-muted-foreground">Home visits come here. Clicking your home on the map is optional but makes it exact.</p>
            {err("map")}
            <MapPicker value={point} onPick={(lon, lat) => { setPoint([Math.round(lon * 1e5) / 1e5, Math.round(lat * 1e5) / 1e5]); setErrors({ ...errors, map: undefined }); }} height={260} />
            {point && <p className="text-xs text-muted-foreground">📍 Picked on the map.</p>}
          </div>

          <div className="grid grid-cols-2 gap-3 text-sm">
            <p className="col-span-2 font-medium">Your login</p>
            <label className="col-span-2 space-y-1"><span>Username {req}</span><input className={input} value={f.username} onChange={set("username")} autoComplete="username" />{err("username")}</label>
            <label className="space-y-1"><span>Password {req} <span className="text-xs text-muted-foreground">(8+ characters)</span></span><input type="password" className={input} value={f.password} onChange={set("password")} autoComplete="new-password" /></label>
            <label className="space-y-1"><span>Password again {req}</span><input type="password" className={input} value={f.password2} onChange={set("password2")} autoComplete="new-password" /></label>
          </div>

          {missing.length > 0 && <p className="text-sm text-muted-foreground">Still needed: {missing.join(", ")}.</p>}
          <Button className="w-full" disabled={!accepted || missing.length > 0 || busy} onClick={submit}>{busy ? "Creating your account…" : "Create account"}</Button>
        </fieldset>
      </div>
    </div>
  );
}
