"use client";

// Public client intake form — no authentication required.
// Mirrors the backend POST /api/public/requests contract (validated server-side).
import { useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";

const BUDGETS = ["Under $1k", "$1k–$5k", "$5k–$15k", "$15k–$50k", "$50k+"];

type Done = { id: number };

export default function IntakePage() {
  const [form, setForm] = useState({
    client_name: "",
    client_email: "",
    company: "",
    budget_range: BUDGETS[1],
    description: "",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState<Done | null>(null);

  const set = (k: keyof typeof form) => (e: any) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (form.description.trim().length < 20) {
      setError("Please describe your project in at least 20 characters.");
      return;
    }
    setBusy(true);
    try {
      const r = await api.publicCreateRequest(form);
      setDone({ id: r.id });
    } catch (err: any) {
      setError(String(err?.message || "Something went wrong. Try again."));
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <main className="min-h-screen bg-zinc-950 text-zinc-100 flex items-center justify-center p-6">
        <div className="card max-w-lg w-full text-center py-12">
          <div className="text-5xl mb-4">✅</div>
          <h1 className="text-2xl font-bold mb-2">Request received!</h1>
          <p className="text-zinc-400 mb-1">
            Your project request was submitted successfully.
          </p>
          <p className="text-zinc-500 text-sm mb-6">
            Reference&nbsp;<span className="font-mono text-zinc-300">#{done.id}</span>{" "}
            — our team will review it and follow up by email shortly.
          </p>
          <button
            className="btn btn-primary"
            onClick={() => {
              setDone(null);
              setForm({ client_name: "", client_email: "", company: "", budget_range: BUDGETS[1], description: "" });
            }}
          >
            Submit another request
          </button>
        </div>
      </main>
    );
  }

  return (
    <main className="min-h-screen bg-zinc-950 text-zinc-100">
      <header className="border-b border-zinc-800 px-6 py-4 flex items-center justify-between">
        <Link href="/intake" className="font-bold text-lg">
          🚀 LaunchDesk
        </Link>
        <Link href="/login" className="text-sm text-zinc-400 hover:text-zinc-100">
          Team sign in →
        </Link>
      </header>

      <div className="max-w-2xl mx-auto px-6 py-12">
        <h1 className="text-3xl font-bold mb-2">Start a project</h1>
        <p className="text-zinc-400 mb-8">
          Tell us what you need in plain English. We&apos;ll turn it into a plan with
          milestones, tasks and a transparent quote.
        </p>

        <form onSubmit={submit} className="card space-y-5">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block">
              <span className="label">Your name *</span>
              <input
                className="input"
                required
                maxLength={100}
                value={form.client_name}
                onChange={set("client_name")}
                placeholder="Jane Doe"
              />
            </label>
            <label className="block">
              <span className="label">Email *</span>
              <input
                className="input"
                type="email"
                required
                maxLength={200}
                value={form.client_email}
                onChange={set("client_email")}
                placeholder="jane@restaurant.com"
              />
            </label>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block">
              <span className="label">Company</span>
              <input
                className="input"
                maxLength={150}
                value={form.company}
                onChange={set("company")}
                placeholder="Bella Cucina"
              />
            </label>
            <label className="block">
              <span className="label">Budget range</span>
              <select className="input" value={form.budget_range} onChange={set("budget_range")}>
                {BUDGETS.map((b) => (
                  <option key={b}>{b}</option>
                ))}
              </select>
            </label>
          </div>

          <label className="block">
            <span className="label">Project description *</span>
            <textarea
              className="input min-h-[140px]"
              required
              minLength={20}
              maxLength={5000}
              value={form.description}
              onChange={set("description")}
              placeholder="I need a website for my restaurant with online reservations, an admin panel and customer notifications…"
            />
            <span className="text-xs text-zinc-500">
              {form.description.length}/5000 characters
            </span>
          </label>

          {error && (
            <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm px-4 py-3">
              {error}
            </div>
          )}

          <button className="btn btn-primary w-full" disabled={busy}>
            {busy ? "Submitting…" : "Submit project request"}
          </button>
          <p className="text-xs text-zinc-500 text-center">
            No account needed. You&apos;ll receive status updates by email.
          </p>
        </form>
      </div>
    </main>
  );
}
