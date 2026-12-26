"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, type Plan, type Req, type User } from "@/lib/api";
import { isAdmin, restoreSession } from "@/lib/session";
import Shell from "@/components/Shell";
import { PriorityBadge, RequestBadge } from "@/components/Badges";
import { timeAgo } from "@/lib/ui";

export default function RequestsPage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [requests, setRequests] = useState<Req[]>([]);
  const [openId, setOpenId] = useState<number | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [planLoading, setPlanLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function load() {
    try {
      setRequests(await api.listRequests());
    } catch (e: any) {
      setError(e.message);
    }
  }

  useEffect(() => {
    restoreSession().then(async (u) => {
      if (!u) return router.replace("/login");
      setUser(u);
      await load();
      setChecking(false);
    });
  }, [router]);

  async function viewPlan(id: number) {
    setOpenId((cur) => (cur === id ? null : id));
    setPlan(null);
    setError("");
    if (openId === id) return;
    setPlanLoading(true);
    try {
      setPlan(await api.getPlan(id));
    } catch (e: any) {
      // no plan yet — offer to generate one
      setError("");
    } finally {
      setPlanLoading(false);
    }
  }

  async function generate(id: number) {
    setBusy(true);
    setError("");
    try {
      setPlan(await api.generatePlan(id));
      setOpenId(id);
      await load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function approve(id: number) {
    setBusy(true);
    setError("");
    try {
      const res = await api.approvePlan(id);
      setNotice(`Plan approved — project #${res.project_id} created with ${res.tasks_created} tasks.`);
      await load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function reject(id: number) {
    setBusy(true);
    try {
      await api.rejectRequest(id);
      await load();
      setOpenId(null);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  if (checking || !user) {
    return <div className="grid min-h-screen place-items-center text-slate-400">Loading…</div>;
  }

  const admin = isAdmin(user);
  const canMutate = user.role !== "demo";

  return (
    <Shell user={user}>
      <div className="mb-6 flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-white">Client requests &amp; AI plans</h1>
          <p className="text-sm text-slate-400">
            Brief → AI task plan → human approval → project. Nothing is created without review.
          </p>
        </div>
        <Link href="/intake" className="btn-primary">+ New request</Link>
      </div>

      {notice && (
        <p className="mb-4 rounded-lg bg-emerald-500/10 px-3 py-2 text-sm text-emerald-300">{notice}</p>
      )}
      {error && (
        <p className="mb-4 rounded-lg bg-rose-500/10 px-3 py-2 text-sm text-rose-300">{error}</p>
      )}

      <div className="space-y-3">
        {requests.map((r) => (
          <div key={r.id} className="card">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="font-semibold text-white">{r.company || r.client_name}</h2>
                  <RequestBadge status={r.status} />
                  {r.has_plan && <span className="badge bg-indigo-500/20 text-indigo-300">AI plan</span>}
                  {r.project_id && (
                    <Link href={`/projects/${r.project_id}`} className="badge bg-emerald-500/20 text-emerald-300 hover:underline">
                      Project #{r.project_id} →
                    </Link>
                  )}
                </div>
                <p className="mt-1 text-xs text-slate-500">
                  {r.client_name} · {r.client_email} · {r.budget_range || "no budget"} · {timeAgo(r.created_at)}
                </p>
                <p className="mt-2 line-clamp-2 max-w-3xl text-sm text-slate-400">{r.description}</p>
              </div>
              <div className="flex shrink-0 flex-wrap gap-2">
                {canMutate && !r.has_plan && r.status !== "rejected" && (
                  <button className="btn-primary" onClick={() => generate(r.id)} disabled={busy}>
                    ✨ Generate plan
                  </button>
                )}
                {r.has_plan && (
                  <button className="btn-ghost" onClick={() => viewPlan(r.id)}>
                    {openId === r.id ? "Hide plan" : "Review plan"}
                  </button>
                )}
              </div>
            </div>

            {openId === r.id && (
              <div className="mt-4 border-t border-edge pt-4">
                {planLoading ? (
                  <p className="text-sm text-slate-500">Loading plan…</p>
                ) : plan ? (
                  <>
                    <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                      <span className="badge bg-violet-500/20 text-violet-300">model: {plan.model_used}</span>
                      <span>{plan.tasks.length} tasks · {plan.milestones.length} milestones</span>
                      {plan.approved && <span className="badge bg-emerald-500/20 text-emerald-300">approved ✓</span>}
                    </div>
                    <p className="mb-4 text-sm text-slate-300">{plan.summary}</p>
                    <ol className="space-y-2">
                      {plan.tasks.map((t, i) => (
                        <li key={i} className="rounded-lg bg-ink p-3">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-xs text-slate-500">#{i + 1}</span>
                            <span className="text-sm font-medium text-slate-200">{t.title}</span>
                            <PriorityBadge priority={t.priority} />
                            <span className="ml-auto text-[11px] text-slate-500">
                              {t.milestone} · {t.estimate_hours}h
                            </span>
                          </div>
                          {t.acceptance_criteria && (
                            <p className="mt-1 text-xs text-slate-500">✓ {t.acceptance_criteria}</p>
                          )}
                        </li>
                      ))}
                    </ol>
                    {!plan.approved && canMutate && (
                      <div className="mt-4 flex gap-2">
                        {admin ? (
                          <>
                            <button className="btn-primary" onClick={() => approve(r.id)} disabled={busy}>
                              ✔ Approve &amp; create project
                            </button>
                            <button className="btn-danger" onClick={() => reject(r.id)} disabled={busy}>
                              Reject
                            </button>
                          </>
                        ) : (
                          <p className="text-xs text-slate-500">Only admins can approve plans.</p>
                        )}
                        <button className="btn-ghost ml-auto" onClick={() => generate(r.id)} disabled={busy}>
                          ↻ Regenerate
                        </button>
                      </div>
                    )}
                  </>
                ) : (
                  <div className="flex items-center gap-3">
                    <p className="text-sm text-slate-500">No plan stored for this request yet.</p>
                    {canMutate && (
                      <button className="btn-primary" onClick={() => generate(r.id)} disabled={busy}>
                        ✨ Generate plan now
                      </button>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
        {requests.length === 0 && (
          <p className="text-sm text-slate-500">
            No requests yet. Share the public intake form or add one manually.
          </p>
        )}
      </div>
    </Shell>
  );
}
