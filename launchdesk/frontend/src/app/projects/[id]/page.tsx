"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { api, type Task, type User } from "@/lib/api";
import { restoreSession } from "@/lib/session";
import Shell from "@/components/Shell";
import { PriorityBadge, Progress, StatusBadge } from "@/components/Badges";
import { STATUS_LABELS } from "@/lib/ui";

const COLUMNS = ["backlog", "todo", "in_progress", "review", "done"] as const;
type Col = (typeof COLUMNS)[number];

type Detail = Awaited<ReturnType<typeof api.getProject>>;

export default function ProjectBoardPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const pid = Number(params?.id);

  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [data, setData] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  const [openTask, setOpenTask] = useState<Task | null>(null);
  const [dragId, setDragId] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await api.getProject(pid));
    } catch (e: any) {
      setError(e.message || "Project not found");
    }
  }, [pid]);

  useEffect(() => {
    restoreSession().then(async (u) => {
      if (!u) return router.replace("/login");
      setUser(u);
      await load();
      setChecking(false);
    });
  }, [router, load]);

  async function moveTask(taskId: number, status: Col) {
    setError("");
    try {
      await api.updateTask(taskId, { status });
      await load();
      setOpenTask((t) => (t && t.id === taskId ? { ...t, status } : t));
    } catch (e: any) {
      setError(e.message);
    }
  }

  if (checking || !user) {
    return <div className="grid min-h-screen place-items-center text-slate-400">Loading…</div>;
  }
  if (!data) {
    return (
      <Shell user={user}>
        <p className="text-sm text-rose-300">{error || "Project not found"}</p>
        <Link href="/projects" className="btn-ghost mt-4">← Back to projects</Link>
      </Shell>
    );
  }

  const canDrag = user.role !== "demo"; // demo is read-only server-side too
  const byCol: Record<Col, Task[]> = { backlog: [], todo: [], in_progress: [], review: [], done: [] };
  for (const t of data.tasks) (byCol as any)[t.status]?.push(t) ?? byCol.backlog.push(t);

  return (
    <Shell user={user}>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <Link href="/projects" className="text-xs text-indigo-400 hover:underline">
            ← All projects
          </Link>
          <h1 className="text-xl font-bold text-white">{data.project.name}</h1>
          <p className="text-sm text-slate-400">
            Client: {data.project.client || "—"} · {data.tasks.length} tasks
          </p>
        </div>
        <div className="w-48">
          <div className="mb-1 flex justify-between text-xs text-slate-400">
            <span>Progress</span>
            <span>{data.project.progress}%</span>
          </div>
          <Progress value={data.project.progress} />
        </div>
      </div>

      {error && <p className="mb-4 rounded-lg bg-rose-500/10 px-3 py-2 text-sm text-rose-300">{error}</p>}
      {!canDrag && (
        <p className="mb-4 rounded-lg bg-amber-500/10 px-3 py-2 text-xs text-amber-300">
          Demo mode is read-only — drag &amp; drop and editing are disabled for the demo account.
        </p>
      )}

      {data.milestones.length > 0 && (
        <div className="mb-4 flex flex-wrap gap-2">
          {data.milestones.map((m) => (
            <span key={m.id} className="badge bg-violet-500/15 text-violet-300">
              🏁 {m.name}
            </span>
          ))}
        </div>
      )}

      {/* Kanban board */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3 xl:grid-cols-5">
        {COLUMNS.map((col) => (
          <div
            key={col}
            onDragOver={(e) => canDrag && e.preventDefault()}
            onDrop={() => {
              if (canDrag && dragId != null) moveTask(dragId, col);
              setDragId(null);
            }}
            className="rounded-xl border border-edge bg-panel/60 p-2"
          >
            <div className="mb-2 flex items-center justify-between px-1">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                {STATUS_LABELS[col]}
              </h2>
              <span className="badge bg-edge text-slate-400">{byCol[col].length}</span>
            </div>
            <div className="min-h-[80px] space-y-2">
              {byCol[col].map((t) => (
                <button
                  key={t.id}
                  draggable={canDrag}
                  onDragStart={() => setDragId(t.id)}
                  onClick={() => setOpenTask(t)}
                  className="block w-full rounded-lg border border-edge bg-ink p-3 text-left hover:border-indigo-500/50"
                >
                  <p className="mb-2 text-sm font-medium leading-snug text-slate-200">{t.title}</p>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <PriorityBadge priority={t.priority} />
                    {t.due_date && new Date(t.due_date) < new Date() && t.status !== "done" && (
                      <span className="badge bg-rose-500/20 text-rose-300">overdue</span>
                    )}
                    <span className="ml-auto text-[11px] text-slate-500">{t.estimate_hours}h</span>
                  </div>
                </button>
              ))}
              {byCol[col].length === 0 && (
                <p className="px-1 py-4 text-center text-xs text-slate-600">Drop tasks here</p>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* task detail drawer */}
      {openTask && (
        <TaskDrawer
          task={openTask}
          readOnly={!canDrag}
          onClose={() => setOpenTask(null)}
          onStatus={(s) => moveTask(openTask.id, s as Col)}
        />
      )}
    </Shell>
  );
}

function TaskDrawer({
  task,
  readOnly,
  onClose,
  onStatus,
}: {
  task: Task;
  readOnly: boolean;
  onClose: () => void;
  onStatus: (s: string) => void;
}) {
  const [comments, setComments] = useState<Awaited<ReturnType<typeof api.comments>>>([]);
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.comments(task.id).then(setComments).catch(() => {});
  }, [task.id]);

  async function addComment(e: React.FormEvent) {
    e.preventDefault();
    if (!body.trim()) return;
    setBusy(true);
    try {
      const c = await api.addComment(task.id, body.trim());
      setComments((cs) => [...cs, c as any]);
      setBody("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-30 flex justify-end bg-black/60" onClick={onClose}>
      <aside
        className="h-full w-full max-w-md overflow-y-auto border-l border-edge bg-panel p-5"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-3 flex items-start justify-between">
          <StatusBadge status={task.status} />
          <button className="btn-ghost" onClick={onClose}>✕</button>
        </div>
        <h2 className="text-lg font-bold text-white">{task.title}</h2>
        {task.description && <p className="mt-2 text-sm text-slate-400">{task.description}</p>}

        <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
          <div><dt className="text-xs uppercase text-slate-500">Priority</dt><dd><PriorityBadge priority={task.priority} /></dd></div>
          <div><dt className="text-xs uppercase text-slate-500">Estimate</dt><dd className="text-slate-300">{task.estimate_hours}h</dd></div>
          <div><dt className="text-xs uppercase text-slate-500">Due</dt><dd className="text-slate-300">{task.due_date ? new Date(task.due_date).toLocaleDateString() : "—"}</dd></div>
          <div><dt className="text-xs uppercase text-slate-500">Assignee</dt><dd className="text-slate-300">{task.assignee_id ? `User #${task.assignee_id}` : "Unassigned"}</dd></div>
        </dl>

        {task.acceptance_criteria && (
          <div className="mt-4 rounded-lg bg-ink p-3">
            <p className="mb-1 text-xs font-semibold uppercase text-slate-500">Acceptance criteria</p>
            <p className="whitespace-pre-wrap text-sm text-slate-300">{task.acceptance_criteria}</p>
          </div>
        )}

        {!readOnly && (
          <div className="mt-4">
            <p className="label">Move to</p>
            <div className="flex flex-wrap gap-2">
              {COLUMNS.filter((c) => c !== task.status).map((c) => (
                <button key={c} className="btn-ghost" onClick={() => onStatus(c)}>
                  {STATUS_LABELS[c]}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="mt-6">
          <p className="label">Comments ({comments.length})</p>
          <ul className="space-y-2">
            {comments.map((c) => (
              <li key={c.id} className="rounded-lg bg-ink p-3 text-sm text-slate-300">
                {c.body}
                <span className="mt-1 block text-[11px] text-slate-500">
                  {new Date(c.created_at).toLocaleString()}
                </span>
              </li>
            ))}
          </ul>
          {!readOnly && (
            <form onSubmit={addComment} className="mt-3 flex gap-2">
              <input
                className="input"
                placeholder="Add a comment…"
                value={body}
                onChange={(e) => setBody(e.target.value)}
                maxLength={4000}
              />
              <button className="btn-primary" disabled={busy || !body.trim()}>Send</button>
            </form>
          )}
        </div>
      </aside>
    </div>
  );
}
