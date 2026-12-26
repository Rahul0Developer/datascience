"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, type User } from "@/lib/api";
import { restoreSession } from "@/lib/session";
import Shell from "@/components/Shell";
import { Progress } from "@/components/Badges";

export default function Home() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [stats, setStats] = useState<Awaited<ReturnType<typeof api.stats>> | null>(null);
  const [projects, setProjects] = useState<Awaited<ReturnType<typeof api.listProjects>>>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    restoreSession().then(async (u) => {
      if (!u) {
        router.replace("/login");
        return;
      }
      setUser(u);
      try {
        const [s, p] = await Promise.all([api.stats(), api.listProjects()]);
        setStats(s);
        setProjects(p);
      } catch (e: any) {
        setError(e.message || "Failed to load dashboard");
      } finally {
        setChecking(false);
      }
    });
  }, [router]);

  if (checking || !user) {
    return <div className="grid min-h-screen place-items-center text-slate-400">Loading…</div>;
  }

  const cards = stats
    ? [
        { label: "Projects", value: stats.total_projects, sub: `${stats.active_projects} active` },
        { label: "Pending requests", value: stats.pending_requests, sub: "awaiting planning" },
        { label: "Tasks done", value: `${stats.done_tasks}/${stats.total_tasks}`, sub: `${stats.completion_rate}% completion` },
        { label: "Overdue tasks", value: stats.overdue_tasks, sub: stats.overdue_tasks ? "needs attention" : "all on track" },
      ]
    : [];

  const COLUMNS = ["backlog", "todo", "in_progress", "review", "done"] as const;

  return (
    <Shell user={user}>
      <div className="mb-6 flex items-end justify-between">
        <div>
          <h1 className="text-xl font-bold text-white">Welcome back, {user.name.split(" ")[0]} 👋</h1>
          <p className="text-sm text-slate-400">Delivery overview across all client projects.</p>
        </div>
        <Link href="/intake" className="btn-primary hidden sm:inline-flex">
          + New client request
        </Link>
      </div>

      {error && (
        <p className="mb-4 rounded-lg bg-rose-500/10 px-4 py-3 text-sm text-rose-300">{error}</p>
      )}

      {/* stat cards */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {cards.map((c) => (
          <div key={c.label} className="card">
            <p className="text-xs uppercase tracking-wide text-slate-500">{c.label}</p>
            <p className="mt-1 text-2xl font-bold text-white">{c.value}</p>
            <p className="text-xs text-slate-400">{c.sub}</p>
          </div>
        ))}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        {/* task pipeline */}
        <div className="card lg:col-span-2">
          <h2 className="mb-3 text-sm font-semibold text-white">Task pipeline</h2>
          {stats && (
            <div className="grid grid-cols-5 gap-2">
              {COLUMNS.map((col) => (
                <div key={col} className="rounded-lg bg-ink p-3 text-center">
                  <p className="text-xl font-bold text-white">{stats.status_breakdown[col] ?? 0}</p>
                  <p className="mt-1 text-[11px] capitalize text-slate-400">
                    {col.replace("_", " ")}
                  </p>
                </div>
              ))}
            </div>
          )}
          <h3 className="mb-2 mt-6 text-sm font-semibold text-white">Projects</h3>
          <div className="space-y-3">
            {projects.slice(0, 5).map((p) => (
              <Link
                key={p.id}
                href={`/projects/${p.id}`}
                className="block rounded-lg border border-edge bg-ink p-3 hover:border-indigo-500/50"
              >
                <div className="mb-2 flex items-center justify-between">
                  <span className="text-sm font-medium text-white">{p.name}</span>
                  <span className="text-xs text-slate-400">
                    {p.done_count}/{p.task_count} tasks
                  </span>
                </div>
                <Progress value={p.progress} />
              </Link>
            ))}
            {projects.length === 0 && (
              <p className="text-sm text-slate-500">No projects yet — approve a request plan to create one.</p>
            )}
          </div>
        </div>

        {/* workload + activity */}
        <div className="space-y-6">
          <div className="card">
            <h2 className="mb-3 text-sm font-semibold text-white">Team workload</h2>
            <div className="space-y-2">
              {stats?.workload.map((w) => (
                <div key={w.email} className="flex items-center justify-between text-sm">
                  <span className="text-slate-300">{w.user}</span>
                  <span className="text-slate-500">
                    {w.open_tasks} open · {w.open_hours}h
                  </span>
                </div>
              ))}
              {!stats?.workload.length && (
                <p className="text-sm text-slate-500">No team members with open tasks.</p>
              )}
            </div>
          </div>

          <div className="card">
            <h2 className="mb-3 text-sm font-semibold text-white">Recent activity</h2>
            <ul className="space-y-2">
              {stats?.recent_activity.slice(0, 8).map((a) => (
                <li key={a.id} className="text-xs leading-relaxed">
                  <span className="font-medium text-slate-300">{a.actor_email}</span>{" "}
                  <span className="text-slate-500">
                    {a.action}
                    {a.detail ? ` — ${a.detail}` : ""}
                  </span>
                </li>
              ))}
              {!stats?.recent_activity.length && (
                <li className="text-sm text-slate-500">Nothing yet.</li>
              )}
            </ul>
          </div>
        </div>
      </div>
    </Shell>
  );
}
