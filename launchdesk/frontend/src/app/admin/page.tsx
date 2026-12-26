"use client";

// Admin page — webhook endpoints, delivery log with retry, and audit trail.
// Read-only for the demo account (mutations are also blocked server-side).
import { useCallback, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/api";
import type { User } from "@/lib/api";

const EVENTS = [
  "request.created",
  "plan.generated",
  "plan.approved",
  "project.created",
  "task.created",
  "task.updated",
  "task.deleted",
  "comment.added",
];

function timeAgo(iso: string) {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return `${Math.floor(s)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

export default function AdminPage() {
  const [user, setUser] = useState<User | null>(null);
  const [endpoints, setEndpoints] = useState<any[]>([]);
  const [deliveries, setDeliveries] = useState<any[]>([]);
  const [audit, setAudit] = useState<any[]>([]);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"webhooks" | "deliveries" | "audit">("webhooks");

  // create-endpoint form
  const [url, setUrl] = useState("");
  const [selectedEvents, setSelectedEvents] = useState<string[]>(EVENTS);
  const [busy, setBusy] = useState(false);

  const isAdmin = user?.role === "admin";
  const readOnly = !isAdmin; // demo + member accounts get read-only views here

  const load = useCallback(async () => {
    try {
      const [u, eps, ds, au] = await Promise.all([
        api.me(),
        api.webhooks().catch(() => []),
        api.deliveries().catch(() => []),
        api.audit().catch(() => []),
      ]);
      setUser(u);
      setEndpoints(eps);
      setDeliveries(ds);
      setAudit(au);
    } catch (e: any) {
      setError(e?.message || "Failed to load");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function addEndpoint(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await api.createWebhook(url.trim(), selectedEvents.join(",") || "*");
      setUrl("");
      await load();
    } catch (err: any) {
      setError(err?.message || "Failed to create webhook");
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: number) {
    if (!confirm("Delete this webhook endpoint?")) return;
    try {
      await api.deleteWebhook(id);
      await load();
    } catch (err: any) {
      setError(err?.message || "Failed to delete");
    }
  }

  async function retry(id: number) {
    try {
      await api.retryDelivery(id);
      setTimeout(load, 1500);
    } catch (err: any) {
      setError(err?.message || "Retry failed");
    }
  }

  const stateBadge = (st: string) =>
    st === "delivered"
      ? "bg-emerald-500/15 text-emerald-400"
      : st === "dead"
      ? "bg-rose-500/15 text-rose-400"
      : st === "failed"
      ? "bg-amber-500/15 text-amber-400"
      : "bg-slate-500/15 text-slate-400";

  if (!user) {
    return (
      <div className="grid min-h-screen place-items-center text-slate-400">
        Loading…
      </div>
    );
  }

  return (
    <Shell user={user}>
      {error && (
        <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm px-4 py-3 mb-4">
          {error}
        </div>
      )}

      <div className="flex gap-2 mb-6">
        {(["webhooks", "deliveries", "audit"] as const).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-4 py-2 rounded-lg text-sm font-medium ${
              tab === t ? "bg-indigo-600 text-white" : "bg-zinc-800 text-zinc-400 hover:text-zinc-100"
            }`}
          >
            {t === "webhooks" ? "Endpoints" : t === "deliveries" ? "Delivery log" : "Audit log"}
          </button>
        ))}
      </div>

      {tab === "webhooks" && (
        <div className="space-y-6">
          {isAdmin && (
            <form onSubmit={addEndpoint} className="card space-y-4">
              <h2 className="font-semibold">Register a webhook endpoint</h2>
              <input
                className="input"
                type="url"
                required
                placeholder="https://your-server.example/hooks/launchdesk"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
              <div className="flex flex-wrap gap-2">
                {EVENTS.map((ev) => {
                  const on = selectedEvents.includes(ev);
                  return (
                    <button
                      type="button"
                      key={ev}
                      onClick={() =>
                        setSelectedEvents((sel) =>
                          on ? sel.filter((x) => x !== ev) : [...sel, ev]
                        )
                      }
                      className={`text-xs px-2.5 py-1 rounded-full border ${
                        on
                          ? "border-indigo-500 bg-indigo-500/20 text-indigo-300"
                          : "border-zinc-700 text-zinc-500"
                      }`}
                    >
                      {ev}
                    </button>
                  );
                })}
              </div>
              <button className="btn btn-primary" disabled={busy}>
                {busy ? "Creating…" : "Create endpoint"}
              </button>
              <p className="text-xs text-zinc-500">
                Outgoing events are HMAC-SHA256 signed (X-LaunchDesk-Signature) and retried
                with exponential backoff up to 5 attempts.
              </p>
            </form>
          )}

          <div className="card overflow-x-auto p-0">
            <table className="w-full text-sm">
              <thead className="text-left text-zinc-500 border-b border-zinc-800">
                <tr>
                  <th className="px-4 py-3">URL</th>
                  <th className="px-4 py-3">Events</th>
                  <th className="px-4 py-3">Active</th>
                  {isAdmin && <th className="px-4 py-3" />}
                </tr>
              </thead>
              <tbody>
                {endpoints.length === 0 && (
                  <tr>
                    <td colSpan={4} className="px-4 py-8 text-center text-zinc-500">
                      No webhook endpoints registered yet.
                    </td>
                  </tr>
                )}
                {endpoints.map((w) => (
                  <tr key={w.id} className="border-b border-zinc-800/60 last:border-0">
                    <td className="px-4 py-3 font-mono text-xs break-all">{w.url}</td>
                    <td className="px-4 py-3 text-xs text-zinc-400">{w.events}</td>
                    <td className="px-4 py-3">
                      <span className={`badge ${w.active ? "bg-emerald-500/15 text-emerald-400" : "bg-slate-500/15 text-slate-400"}`}>
                        {w.active ? "active" : "inactive"}
                      </span>
                    </td>
                    {isAdmin && (
                      <td className="px-4 py-3 text-right">
                        <button onClick={() => remove(w.id)} className="text-red-400 hover:text-red-300 text-xs">
                          Delete
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "deliveries" && (
        <div className="card overflow-x-auto p-0">
          <table className="w-full text-sm">
            <thead className="text-left text-zinc-500 border-b border-zinc-800">
              <tr>
                <th className="px-4 py-3">Event</th>
                <th className="px-4 py-3">State</th>
                <th className="px-4 py-3">Attempts</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">When</th>
                <th className="px-4 py-3" />
              </tr>
            </thead>
            <tbody>
              {deliveries.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-zinc-500">
                    No deliveries yet — they appear when events fire.
                  </td>
                </tr>
              )}
              {deliveries.map((d) => (
                <tr key={d.id} className="border-b border-zinc-800/60 last:border-0">
                  <td className="px-4 py-3 font-mono text-xs">{d.event}</td>
                  <td className="px-4 py-3">
                    <span className={`badge ${stateBadge(d.state)}`}>{d.state}</span>
                  </td>
                  <td className="px-4 py-3 text-zinc-400">{d.attempt}</td>
                  <td className="px-4 py-3 text-zinc-400">{d.status_code ?? "—"}</td>
                  <td className="px-4 py-3 text-zinc-500 text-xs">{timeAgo(d.updated_at || d.created_at)}</td>
                  <td className="px-4 py-3 text-right">
                    {(d.state === "failed" || d.state === "dead") && isAdmin && (
                      <button onClick={() => retry(d.id)} className="text-indigo-400 hover:text-indigo-300 text-xs">
                        Retry now
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === "audit" && (
        <div className="card overflow-x-auto p-0">
          <table className="w-full text-sm">
            <thead className="text-left text-zinc-500 border-b border-zinc-800">
              <tr>
                <th className="px-4 py-3">Actor</th>
                <th className="px-4 py-3">Action</th>
                <th className="px-4 py-3">Entity</th>
                <th className="px-4 py-3">Detail</th>
                <th className="px-4 py-3">When</th>
              </tr>
            </thead>
            <tbody>
              {audit.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-zinc-500">
                    Audit log is empty{readOnly ? " for this account." : "."}
                  </td>
                </tr>
              )}
              {audit.map((a) => (
                <tr key={a.id} className="border-b border-zinc-800/60 last:border-0">
                  <td className="px-4 py-3 text-zinc-300 text-xs">{a.actor_email}</td>
                  <td className="px-4 py-3">
                    <span className="badge bg-slate-500/15 text-slate-400 font-mono">{a.action}</span>
                  </td>
                  <td className="px-4 py-3 text-zinc-400 text-xs">{a.entity_type}</td>
                  <td className="px-4 py-3 text-zinc-500 text-xs max-w-[320px] truncate">{a.detail}</td>
                  <td className="px-4 py-3 text-zinc-500 text-xs whitespace-nowrap">{timeAgo(a.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Shell>
  );
}
