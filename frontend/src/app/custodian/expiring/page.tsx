"use client";
// Records custodian: records whose retention period ends soon (DM-002), and their destruction (DM-003, DM-004).
// The custodian sees IDs and dates only, never clinical content (SY-002).
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import * as api from "@/lib/api";
import type { DestructionLogRead, ExpiringRecord } from "@/lib/types";

const fmt = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Taipei", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });

function daysLabel(d: number) {
  if (d < 0) return <span className="font-medium text-red-700">expired {-d} day{d === -1 ? "" : "s"} ago</span>;
  if (d === 0) return <span className="font-medium text-red-700">expires today</span>;
  return <span className={d <= 7 ? "font-medium text-orange-700" : ""}>{d} days left</span>;
}

export default function ExpiringRecordsPage() {
  const [within, setWithin] = useState(30);
  const [type, setType] = useState<"" | "diagnosis" | "evidence">("");
  const [rows, setRows] = useState<ExpiringRecord[]>([]);
  const [logs, setLogs] = useState<DestructionLogRead[]>([]);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => {
    api.listExpiringRecords(within, type || undefined).then(setRows).catch((e) => toast.error(e.message));
    api.listDestructionLogs().then((p) => setLogs(p.items)).catch(() => {});
  }, [within, type]);

  useEffect(() => {
    load();
  }, [load]);

  const act = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try {
      await fn();
      toast.success(ok);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(null);
      load();
    }
  };

  const expired = rows.filter((r) => r.days_left <= 0).length;
  const pending = rows.filter((r) => r.pending_destruction_request_id).length;

  return (
    <div className="max-w-5xl space-y-6">
      <h1 className="text-2xl font-semibold">Expiring records</h1>
      <p className="text-sm text-muted-foreground">
        Medical records must be kept at least 7 years (minors: until 7 years after turning 18). A record can only be destroyed after its
        retention date, and only with your approval.
      </p>

      {/* filters */}
      <div className="flex flex-wrap items-end gap-3 text-sm">
        <label className="space-y-1">
          <div className="font-medium">Ending within</div>
          <select className="rounded-md border px-2 py-1.5" value={within} onChange={(e) => setWithin(Number(e.target.value))}>
            <option value={7}>7 days</option>
            <option value={30}>30 days</option>
            <option value={90}>90 days</option>
          </select>
        </label>
        <label className="space-y-1">
          <div className="font-medium">Record type</div>
          <select className="rounded-md border px-2 py-1.5" value={type} onChange={(e) => setType(e.target.value as typeof type)}>
            <option value="">All</option>
            <option value="diagnosis">Diagnosis records</option>
            <option value="evidence">Evidence files</option>
          </select>
        </label>
      </div>

      {/* summary */}
      <div className="grid grid-cols-3 gap-4">
        <Stat label={`${type === "diagnosis" ? "Diagnosis records" : type === "evidence" ? "Evidence files" : "Records"} ending within ${within} days`} value={rows.length} />
        <Stat label="Waiting for your decision" value={pending} tone="amber" />
        <Stat label="Past retention date" value={expired} tone="red" />
      </div>

      {/* table */}
      <table className="w-full text-sm">
        <thead className="border-b text-left text-muted-foreground">
          <tr><th className="py-2">Record</th><th>Patient</th><th>Retained until</th><th>Time left</th><th>Destruction</th></tr>
        </thead>
        <tbody>
          {rows.length === 0 && (
            <tr><td colSpan={5} className="py-6 text-center text-muted-foreground">No records end within {within} days.</td></tr>
          )}
          {rows.map((r) => {
            const key = `${r.record_type}-${r.record_id}`;
            const locked = r.days_left > 0;
            const req = r.pending_destruction_request_id;
            return (
              <tr key={key} className="border-b align-middle">
                <td className="py-3">
                  {r.record_type === "diagnosis" ? "📄 Diagnosis" : r.file_type === "video" ? "🎬 Video" : "🖼️ Image"} #{r.record_id}
                </td>
                <td>#{r.patient_id}</td>
                <td>{r.retention_until}</td>
                <td>{daysLabel(r.days_left)}</td>
                <td>
                  {!req ? (
                    <Button size="sm" variant="outline" disabled={busy !== null}
                      onClick={() => act(key, () => api.requestDestruction(r.record_type, r.record_id), "Destruction requested")}>
                      Request destruction
                    </Button>
                  ) : (
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge value="pending" label={`request #${req} pending`} />
                      {/* A disabled button ignores the mouse, so the hover hint sits on a wrapper around it. */}
                      <span title={locked ? `Locked: this record must be kept until ${r.retention_until}` : undefined} className={locked ? "cursor-not-allowed" : ""}>
                        <Button size="sm" variant="destructive" disabled={locked || busy !== null}
                          onClick={() => {
                            if (!window.confirm(`Permanently destroy ${r.record_type} #${r.record_id}? This cannot be undone.`)) return;
                            act(key, () => api.decideDestruction(req, "approved"), `${r.record_type} #${r.record_id} destroyed`);
                          }}>
                          Approve
                        </Button>
                      </span>
                      <Button size="sm" variant="ghost" disabled={busy !== null}
                        onClick={() => act(key, () => api.decideDestruction(req, "rejected"), "Request rejected; the record is kept")}>
                        Reject
                      </Button>
                      {locked && <span className="text-xs text-muted-foreground">🔒 can be approved from {r.retention_until}</span>}
                    </div>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>

      {/* destruction log */}
      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Destruction log</h2>
        <p className="text-xs text-muted-foreground">What is left after a record is destroyed: IDs, the file fingerprint and who approved it. No medical content.</p>
        <table className="w-full text-sm">
          <thead className="border-b text-left text-muted-foreground">
            <tr><th className="py-2">#</th><th>Record</th><th>Destroyed at</th><th>Approved by</th><th>Method</th><th>File SHA-256</th></tr>
          </thead>
          <tbody>
            {logs.map((l) => (
              <tr key={l.destruction_id} className="border-b">
                <td className="py-2">{l.destruction_id}</td>
                <td>{l.record_type} #{l.record_id}</td>
                <td>{fmt.format(new Date(l.destroyed_at))}</td>
                <td>user #{l.approved_by}</td>
                <td>{l.method.replace("_", " ")}</td>
                <td className="font-mono text-xs text-muted-foreground" title={l.file_sha256 ?? ""}>{l.file_sha256 ? `${l.file_sha256.slice(0, 12)}…` : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: number; tone?: "amber" | "red" }) {
  const color = tone === "red" && value ? "text-red-700" : tone === "amber" && value ? "text-amber-700" : "";
  return (
    <div className="rounded-lg border p-4">
      <div className={`text-3xl font-semibold ${color}`}>{value}</div>
      <div className="text-sm text-muted-foreground">{label}</div>
    </div>
  );
}
