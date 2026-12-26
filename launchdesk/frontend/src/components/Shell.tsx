"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { User } from "@/lib/api";
import { clearSession, isAdmin } from "@/lib/session";

const NAV = [
  { href: "/", label: "Dashboard" },
  { href: "/projects", label: "Projects" },
  { href: "/requests", label: "Requests & AI Plans" },
  { href: "/intake", label: "New Request" },
];

export default function Shell({
  user,
  children,
}: {
  user: User;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();

  function logout() {
    clearSession();
    router.replace("/login");
  }

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 border-b border-edge bg-ink/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center gap-6 px-4 py-3">
          <Link href="/" className="flex items-center gap-2 text-lg font-bold text-white">
            <span className="grid h-7 w-7 place-items-center rounded-lg bg-indigo-600 text-sm">L</span>
            LaunchDesk
          </Link>
          <nav className="hidden flex-1 items-center gap-1 md:flex">
            {NAV.map((n) => (
              <Link
                key={n.href}
                href={n.href}
                className={`rounded-lg px-3 py-1.5 text-sm ${
                  pathname === n.href
                    ? "bg-edge/60 text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {n.label}
              </Link>
            ))}
            {isAdmin(user) && (
              <Link
                href="/admin"
                className={`rounded-lg px-3 py-1.5 text-sm ${
                  pathname === "/admin"
                    ? "bg-edge/60 text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Admin
              </Link>
            )}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            {user.role === "demo" && (
              <span className="badge bg-amber-500/20 text-amber-300">Read-only demo</span>
            )}
            <span className="hidden text-sm text-slate-400 sm:block">{user.name}</span>
            <button className="btn-ghost" onClick={logout}>
              Sign out
            </button>
          </div>
        </div>
        {/* mobile nav */}
        <nav className="flex gap-1 overflow-x-auto px-4 pb-2 md:hidden">
          {[...NAV, ...(isAdmin(user) ? [{ href: "/admin", label: "Admin" }] : [])].map((n) => (
            <Link
              key={n.href}
              href={n.href}
              className={`whitespace-nowrap rounded-lg px-3 py-1 text-xs ${
                pathname === n.href ? "bg-edge/60 text-white" : "text-slate-400"
              }`}
            >
              {n.label}
            </Link>
          ))}
        </nav>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
    </div>
  );
}
