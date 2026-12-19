"use client";
// The privacy notice (DM-008), from the database: read to the end, then Accept.
// Used on Register patient (staff) and as a pop-up on a patient's first login.
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { useAuth } from "@/components/layout/role-provider";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import * as api from "@/lib/api";
import { ApiError } from "@/lib/api";
import type { PrivacyNoticeRead } from "@/lib/types";

/** The newest notice (notices are never edited; a new text is a new version). */
export const latestNotice = (list: PrivacyNoticeRead[]) => [...list].sort((a, b) => b.notice_version - a.notice_version)[0] ?? null;

/** Scrollable notice; `onRead` fires once the reader has reached the end. */
export function NoticeText({ notice, onRead, className = "max-h-64" }: { notice: Pick<PrivacyNoticeRead, "body">; onRead: () => void; className?: string }) {
  const box = useRef<HTMLDivElement>(null);
  const check = useCallback(() => {
    const el = box.current;
    if (el && el.scrollTop + el.clientHeight >= el.scrollHeight - 8) onRead();
  }, [onRead]);
  useEffect(() => { check(); }, [check, notice]); // short text that needs no scrolling counts as read
  return (
    <div ref={box} onScroll={check} className={`space-y-2 overflow-auto rounded-md border bg-[var(--muted)] p-3 text-sm leading-relaxed ${className}`}>
      {notice.body.split(/\n\s*\n/).map((para, i) => <p key={i} className="whitespace-pre-line">{para}</p>)}
    </div>
  );
}

export const ackKey = (username: string, version: number) => `notice-ack:${username}:${version}`;

/** Patients: the newest notice as a pop-up until they accept it (once per notice version). */
export function NoticeGate() {
  const { user, logout } = useAuth();
  const [notice, setNotice] = useState<PrivacyNoticeRead | null>(null);
  const [read, setRead] = useState(false);
  const [busy, setBusy] = useState(false);
  const isPatient = user?.role === "patient" && !!user.patient_id;

  useEffect(() => {
    if (!isPatient || !user) return;
    api.listPrivacyNotices().then((list) => {
      const n = latestNotice(list);
      if (n && !localStorage.getItem(ackKey(user.username, n.notice_version))) setNotice(n);
    }).catch(() => {});
  }, [isPatient, user]);

  if (!notice || !user) return null;
  const accept = async () => {
    setBusy(true);
    try {
      await api.acknowledgeNotice(user.patient_id!, notice.notice_version);
    } catch (e) {
      // 409 = this patient already accepted this version (e.g. when registered): fine.
      if (!(e instanceof ApiError && e.status === 409)) { toast.error((e as Error).message); setBusy(false); return; }
    }
    localStorage.setItem(ackKey(user.username, notice.notice_version), new Date().toISOString());
    setNotice(null);
    setBusy(false);
    toast.success("Thank you. You can use the site now.");
  };
  return (
    <Dialog open onOpenChange={() => {}} disablePointerDismissal>
      <DialogContent className="sm:max-w-xl" showCloseButton={false}>
        <DialogHeader>
          <DialogTitle>Privacy notice</DialogTitle>
          <DialogDescription>Please read how we use your data. Scroll to the end, then accept to continue.</DialogDescription>
        </DialogHeader>
        <NoticeText notice={notice} onRead={() => setRead(true)} className="max-h-[50vh]" />
        <div className="flex flex-wrap items-center gap-2">
          <Button disabled={!read || busy} onClick={accept}>{busy ? "Saving…" : "I have read it and accept"}</Button>
          <Button variant="ghost" onClick={logout}>Log out</Button>
          {!read && <span className="text-xs text-muted-foreground">Scroll to the end to enable Accept.</span>}
        </div>
      </DialogContent>
    </Dialog>
  );
}
