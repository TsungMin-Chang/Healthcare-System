"use client";
// E. Admin: resources (ADM-002), graph sync health (GFR-004, GFR-005, GFR-006) and backups (DM-009).
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import type { BackupRead, CrewAssignmentRead, CrewMemberRead, DoctorRead, PatrolCarRead, ReconciliationReport, SyncEventRead, SyncStatusSummary } from "@/lib/types";
import { DEMO_DATE } from "@/mocks/data";
import { fmtTime } from "@/lib/time";

const TABS = [
  { id: "doctors", label: "Doctors" },
  { id: "cars", label: "Patrol cars" },
  { id: "crew", label: "Crew & shifts" },
  { id: "sync", label: "Graph sync" },
  { id: "backups", label: "Backups" },
] as const;
type Tab = (typeof TABS)[number]["id"];

const fmt = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Taipei", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
const dt = (iso?: string | null) => (iso ? fmt.format(new Date(iso)) : "–");
const th = "border-b text-left text-muted-foreground";

export default function SetupPage() {
  const [tab, setTab] = useState<Tab>("sync");
  return (
    <div className="max-w-5xl space-y-5">
      <h1 className="text-2xl font-semibold">Setup &amp; sync status</h1>
      <div className="flex flex-wrap gap-2 border-b pb-2">
        {TABS.map((t) => <Button key={t.id} size="sm" variant={tab === t.id ? "default" : "ghost"} onClick={() => setTab(t.id)}>{t.label}</Button>)}
      </div>
      {tab === "doctors" && <Doctors />}
      {tab === "cars" && <Cars />}
      {tab === "crew" && <Crew />}
      {tab === "sync" && <Sync />}
      {tab === "backups" && <Backups />}
    </div>
  );
}

function Doctors() {
  const [rows, setRows] = useState<DoctorRead[]>([]);
  useEffect(() => { api.listDoctors().then((p) => setRows(p.items)).catch((e) => toast.error(e.message)); }, []);
  return (
    <table className="w-full text-sm">
      <thead className={th}><tr><th className="py-2">#</th><th>Name</th><th>Department</th><th>License</th><th>Area</th><th>Email</th></tr></thead>
      <tbody>{rows.map((d) => (
        <tr key={d.doctor_id} className="border-b"><td className="py-2">{d.doctor_id}</td><td>{d.full_name}</td><td>{d.specialty_code}</td><td className="font-mono text-xs">{d.license_no}</td><td>{d.practice_area_id ?? "–"}</td><td>{d.email ?? "–"}</td></tr>
      ))}</tbody>
    </table>
  );
}

function Cars() {
  const [rows, setRows] = useState<PatrolCarRead[]>([]);
  useEffect(() => { api.listPatrolCars().then((p) => setRows(p.items)).catch((e) => toast.error(e.message)); }, []);
  return (
    <table className="w-full text-sm">
      <thead className={th}><tr><th className="py-2">#</th><th>Plate</th><th>Model</th><th>Status</th><th>Last seen</th></tr></thead>
      <tbody>{rows.map((c) => (
        <tr key={c.patrol_car_id} className="border-b"><td className="py-2">{c.patrol_car_id}</td><td className="font-medium">{c.plate_number}</td><td>{c.vehicle_model ?? "–"}</td><td><StatusBadge value={c.status} /></td><td>{dt(c.last_seen_at)}</td></tr>
      ))}</tbody>
    </table>
  );
}

function Crew() {
  const [members, setMembers] = useState<CrewMemberRead[]>([]);
  const [shifts, setShifts] = useState<CrewAssignmentRead[]>([]);
  const [cars, setCars] = useState<PatrolCarRead[]>([]);
  useEffect(() => {
    api.listCrewMembers().then((p) => setMembers(p.items)).catch((e) => toast.error(e.message));
    api.listCrewAssignments(DEMO_DATE).then((p) => setShifts(p.items)).catch(() => {});
    api.listPatrolCars().then((p) => setCars(p.items)).catch(() => {});
  }, []);
  const plate = (id: number) => cars.find((c) => c.patrol_car_id === id)?.plate_number ?? `#${id}`;
  return (
    <table className="w-full text-sm">
      <thead className={th}><tr><th className="py-2">#</th><th>Name</th><th>Role</th><th>Status</th><th>Shift on {DEMO_DATE}</th></tr></thead>
      <tbody>{members.map((m) => {
        const s = shifts.filter((x) => x.crew_member_id === m.crew_member_id);
        return (
          <tr key={m.crew_member_id} className="border-b">
            <td className="py-2">{m.crew_member_id}</td><td>{m.full_name}</td><td>{m.role}</td>
            <td><StatusBadge value={m.status === "active" ? "ok" : "past"} label={m.status} /></td>
            <td>{s.length ? s.map((x) => <div key={x.assignment_id}>🚑 {plate(x.patrol_car_id)} · {fmtTime(x.shift_start)}–{fmtTime(x.shift_end)}</div>) : <span className="text-muted-foreground">off</span>}</td>
          </tr>
        );
      })}</tbody>
    </table>
  );
}

/** GFR-004/005/006: is the Neo4j copy up to date with PostgreSQL? */
function Sync() {
  const [status, setStatus] = useState<SyncStatusSummary | null>(null);
  const [failed, setFailed] = useState<SyncEventRead[]>([]);
  const [report, setReport] = useState<ReconciliationReport | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.getSyncStatus().then(setStatus).catch((e) => toast.error(e.message));
    api.listSyncEvents("failed").then((p) => setFailed(p.items)).catch(() => {});
  }, []);
  useEffect(() => { load(); }, [load]);

  const reconcile = async (requeue: boolean) => {
    setBusy(true);
    try {
      const r = await api.runReconciliation(requeue);
      setReport(r);
      toast.success(requeue ? `Re-queued ${r.requeued_events} change(s) for sync` : "Check finished");
      load();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const healthy = status && status.failed === 0 && status.pending < 10;
  return (
    <div className="space-y-4 text-sm">
      <p className="text-muted-foreground">PostgreSQL is the record of truth; Neo4j is a copy for graph queries, updated through an outbox. This shows whether the copy is keeping up.</p>
      {status && (
        <div className="grid grid-cols-4 gap-3">
          <div className="rounded-lg border p-3"><div className={`text-lg font-semibold ${healthy ? "text-[var(--success)]" : "text-[var(--warning)]"}`}>{healthy ? "✓ in sync" : "needs attention"}</div><div className="text-xs text-muted-foreground">lag {status.lag_seconds?.toFixed(1) ?? "–"} s</div></div>
          <div className="rounded-lg border p-3"><div className="text-2xl font-semibold">{status.pending}</div><div className="text-xs text-muted-foreground">waiting to sync</div></div>
          <div className="rounded-lg border p-3"><div className="text-2xl font-semibold">{status.done}</div><div className="text-xs text-muted-foreground">synced</div></div>
          <div className="rounded-lg border p-3"><div className={`text-2xl font-semibold ${status.failed ? "text-[var(--danger)]" : ""}`}>{status.failed}</div><div className="text-xs text-muted-foreground">failed (retried automatically)</div></div>
        </div>
      )}

      {failed.length > 0 && (
        <table className="w-full">
          <thead className={th}><tr><th className="py-2">Change</th><th>Record</th><th>Tries</th><th>Error</th><th>Since</th></tr></thead>
          <tbody>{failed.map((e) => (
            <tr key={e.event_id} className="border-b"><td className="py-2">#{e.event_id} {e.op}</td><td>{e.entity} #{e.entity_id}</td><td>{e.attempts}</td><td className="text-[var(--danger)]">{e.last_error}</td><td>{dt(e.created_at)}</td></tr>
          ))}</tbody>
        </table>
      )}

      <div className="flex flex-wrap gap-2">
        <Button variant="outline" disabled={busy} onClick={() => reconcile(false)}>Compare PostgreSQL and Neo4j</Button>
        <Button disabled={busy} onClick={() => reconcile(true)}>Compare and fix (re-queue)</Button>
      </div>

      {report && (
        <div className="space-y-2 rounded-lg border p-3">
          <div className="font-medium">Reconciliation report · {dt(report.finished_at)}{report.requeued_events ? ` · ${report.requeued_events} re-queued` : ""}</div>
          <table className="w-full">
            <thead className={th}><tr><th className="py-1">Node type</th><th>PostgreSQL</th><th>Neo4j</th><th>Missing in graph</th><th>Extra in graph</th></tr></thead>
            <tbody>{report.labels.map((l) => {
              const ok = l.missing_in_graph.length + l.orphaned_in_graph.length + l.duplicated_in_graph.length === 0;
              return (
                <tr key={l.label} className="border-b">
                  <td className="py-1">{l.label}</td><td>{l.postgres_count}</td><td>{l.graph_count}</td>
                  <td className={l.missing_in_graph.length ? "text-[var(--warning)]" : ""}>{l.missing_in_graph.length ? l.missing_in_graph.map((x) => `#${x}`).join(", ") : "–"}</td>
                  <td>{l.orphaned_in_graph.length ? l.orphaned_in_graph.join(", ") : ok ? "✓" : "–"}</td>
                </tr>
              );
            })}</tbody>
          </table>
          {report.relationships.filter((r) => r.missing_in_graph || r.orphaned_in_graph).map((r) => (
            <div key={r.type} className="text-xs text-muted-foreground">Relationship {r.type}: {r.missing_in_graph} missing, {r.orphaned_in_graph} extra</div>
          ))}
        </div>
      )}
    </div>
  );
}

/** DM-009: daily backups of the database and evidence files. */
function Backups() {
  const [rows, setRows] = useState<BackupRead[]>([]);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => { api.listBackups().then((p) => setRows(p.items)).catch((e) => toast.error(e.message)); }, []);
  useEffect(() => { load(); }, [load]);
  const last = rows[0];
  return (
    <div className="space-y-4 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <span>Last backup: <b>{dt(last?.finished_at ?? last?.started_at)}</b> {last && <StatusBadge value={last.status === "ok" ? "ok" : last.status === "failed" ? "mismatch" : "pending"} label={last.status} />}</span>
        <Button size="sm" disabled={busy} onClick={async () => {
          setBusy(true);
          try { await api.startBackup(); toast.success("Backup started"); load(); } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
        }}>Back up now</Button>
      </div>
      <p className="text-muted-foreground">A backup runs every day at 03:00 to a separate location (electronic medical records rules).</p>
      <table className="w-full">
        <thead className={th}><tr><th className="py-2">#</th><th>Started</th><th>Finished</th><th>Size</th><th>Status</th><th>Checksum</th></tr></thead>
        <tbody>{rows.map((b) => (
          <tr key={b.backup_id} className="border-b">
            <td className="py-2">{b.backup_id}</td><td>{dt(b.started_at)}</td><td>{dt(b.finished_at)}</td>
            <td>{b.size_bytes ? `${(b.size_bytes / 1_000_000).toFixed(1)} MB` : "–"}</td>
            <td><StatusBadge value={b.status === "ok" ? "ok" : b.status === "failed" ? "mismatch" : "pending"} label={b.status} /></td>
            <td className="font-mono text-xs text-muted-foreground" title={b.checksum ?? ""}>{b.checksum ? `${b.checksum.slice(0, 18)}…` : "–"}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}
