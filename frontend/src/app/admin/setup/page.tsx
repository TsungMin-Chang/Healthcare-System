"use client";
// E. Admin: resources with their forms (ADM-002, SD-001), unsigned records (DM-005), graph sync health (GFR-004, GFR-005, GFR-006) and backups (DM-009).
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { CarsSetup, CrewSetup, DoctorsSetup, UnsignedList } from "@/components/setup-forms";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import type { BackupRead, ReconciliationReport, SyncEventRead, SyncStatusSummary } from "@/lib/types";

const TABS = [
  { id: "doctors", label: "Doctors" },
  { id: "cars", label: "Patrol cars" },
  { id: "crew", label: "Crew & shifts" },
  { id: "unsigned", label: "Unsigned records" },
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
    <div className="max-w-6xl space-y-5">
      <h1 className="text-2xl font-semibold">Setup &amp; sync status</h1>
      <div className="flex flex-wrap gap-2 border-b pb-2">
        {TABS.map((t) => <Button key={t.id} size="sm" variant={tab === t.id ? "default" : "ghost"} onClick={() => setTab(t.id)}>{t.label}</Button>)}
      </div>
      {tab === "doctors" && <DoctorsSetup />}
      {tab === "cars" && <CarsSetup />}
      {tab === "crew" && <CrewSetup />}
      {tab === "unsigned" && <UnsignedList />}
      {tab === "sync" && <Sync />}
      {tab === "backups" && <Backups />}
    </div>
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
