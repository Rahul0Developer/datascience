"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, type User } from "@/lib/api";
import { restoreSession } from "@/lib/session";
import Shell from "@/components/Shell";
import { Progress } from "@/components/Badges";

type Project = Awaited<ReturnType<typeof api.listProjects>>[number];

export default function ProjectsPage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [projects, setProjects] = useState<Project[]>([]);
  const [q, setQ] = useState("");
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [client, setClient] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    restoreSession().then(async (u) => {
      if (!u) return router.replace("/login");
      setUser(u);
      try {
        setProjects(await api.listProjects());
      } catch (e: any) {
        setError(e.message);
      } finally {
        setChecking(false);
      }
    });
  }, [router]);

  async function createProject(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const p = await api.createProject({ name, client, description });
      router.push(`/projects/${p.id}`);
    } catch (e: any) {
      setError(e.message);
      setBusy(false);
    }
  }

  if (checking || !user) {
    return <div className="grid min-h-screen place-items-center text-slate-400">Loading…</div>;
  }

  const canEdit = user.role === "admin";
  const filtered = projects.filter(
    (p) =>
      !q ||
      p.name.toLowerCase().includes(q.toLowerCase()) ||
      p.client.toLowerCase().includes(q.toLowerCase())
  );

  return (
    <Shell user={user}>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-white">Projects</h1>
          <p className="text-sm text-slate-400">{projects.length} delivery projects</p>
        </div>
        <div className="flex items-center gap-3">
          <input
            className="input w-56"
            placeholder="Search projects…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          {canEdit && (
            <button className="btn-primary" onClick={() => setCreating((v) => !v)}>
              {creating ? "Cancel" : "+ New project"}
            </button>
          )}
        </div>
      </div>

      {creating && canEdit && (
        <form onSubmit={createProject} className="card mb-6 space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="label">Project name *</label>
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={200} />
            </div>
            <div>
              <label className="label">Client</label>
              <input className="input" value={client} onChange={(e) => setClient(e.target.value)} maxLength={160} />
            </div>
          </div>
          <div>
            <label className="label">Description</label>
            <textarea className="input" rows={2} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={8000} />
          </div>
          {error && <p className="text-sm text-rose-300">{error}</p>}
          <button className="btn-primary" disabled={busy}>{busy ? "Creating…" : "Create project"}</button>
        </form>
      )}

      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {filtered.map((p) => (
          <Link key={p.id} href={`/projects/${p.id}`} className="card block hover:border-indigo-500/50">
            <div className="mb-1 flex items-start justify-between gap-2">
              <h2 className="font-semibold text-white">{p.name}</h2>
              <span className="badge bg-edge text-slate-300">{p.progress}%</span>
            </div>
            <p className="mb-3 text-xs text-slate-500">{p.client || "No client"}</p>
            <Progress value={p.progress} />
            <p className="mt-2 text-xs text-slate-400">
              {p.done_count}/{p.task_count} tasks done
            </p>
          </Link>
        ))}
        {filtered.length === 0 && (
          <p className="col-span-full text-sm text-slate-500">
            No projects found. Approve an AI plan from the Requests page to auto-create one.
          </p>
        )}
      </div>
    </Shell>
  );
}
