"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
import { restoreSession, saveSession } from "@/lib/session";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(true);

  // Skip login if a valid session already exists.
  useEffect(() => {
    restoreSession().then((u) => {
      if (u) router.replace("/");
      else setChecking(false);
    });
  }, [router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const res =
        mode === "login"
          ? await api.login(email, password)
          : await api.register({ email, name, password });
      saveSession(res.access_token, res.user);
      router.replace("/");
    } catch (err: any) {
      setError(err.message || "Something went wrong");
      setBusy(false);
    }
  }

  async function demo() {
    setError("");
    setBusy(true);
    try {
      const res = await api.demoLogin();
      saveSession(res.access_token, res.user);
      router.replace("/");
    } catch (err: any) {
      setError(err.message || "Demo mode unavailable");
      setBusy(false);
    }
  }

  if (checking) {
    return (
      <div className="grid min-h-screen place-items-center text-slate-400">
        Loading…
      </div>
    );
  }

  return (
    <div className="grid min-h-screen place-items-center px-4">
      <div className="w-full max-w-md">
        <div className="mb-6 text-center">
          <div className="mx-auto mb-3 grid h-12 w-12 place-items-center rounded-xl bg-indigo-600 text-xl font-bold text-white">
            L
          </div>
          <h1 className="text-2xl font-bold text-white">LaunchDesk</h1>
          <p className="mt-1 text-sm text-slate-400">
            AI-assisted business request &amp; workflow management
          </p>
        </div>

        <div className="card">
          <div className="mb-4 flex gap-1 rounded-lg bg-ink p-1">
            {(["login", "register"] as const).map((m) => (
              <button
                key={m}
                onClick={() => setMode(m)}
                className={`flex-1 rounded-md py-1.5 text-sm font-medium capitalize ${
                  mode === m ? "bg-indigo-600 text-white" : "text-slate-400"
                }`}
              >
                {m === "login" ? "Sign in" : "Create account"}
              </button>
            ))}
          </div>

          <form onSubmit={submit} className="space-y-3">
            {mode === "register" && (
              <div>
                <label className="label">Name</label>
                <input
                  className="input"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                  minLength={2}
                  maxLength={120}
                  placeholder="Jane Doe"
                />
              </div>
            )}
            <div>
              <label className="label">Email</label>
              <input
                className="input"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                placeholder="you@company.com"
              />
            </div>
            <div>
              <label className="label">Password</label>
              <input
                className="input"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={mode === "register" ? 8 : 1}
                placeholder={mode === "register" ? "Min 8 chars incl. a digit" : "••••••••"}
              />
            </div>
            {error && (
              <p className="rounded-lg bg-rose-500/10 px-3 py-2 text-sm text-rose-300">{error}</p>
            )}
            <button className="btn-primary w-full justify-center" disabled={busy}>
              {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
            </button>
          </form>

          <div className="my-4 flex items-center gap-3 text-xs text-slate-500">
            <span className="h-px flex-1 bg-edge" /> OR <span className="h-px flex-1 bg-edge" />
          </div>

          <button className="btn-ghost w-full justify-center" onClick={demo} disabled={busy}>
            ✨ Explore the live demo (read-only)
          </button>

          <p className="mt-4 text-center text-xs text-slate-500">
            Demo credentials: demo@launchdesk.dev / demo123456 ·{" "}
            <Link href="/intake" className="text-indigo-400 hover:underline">
              Submit a client request without signing in
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
