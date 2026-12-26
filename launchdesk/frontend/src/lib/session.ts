// Tiny client-side session store (localStorage-backed, no extra deps).
import { api, type User } from "./api";

const KEY = "ld_token";
const USER_KEY = "ld_user";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(KEY);
}

export function getStoredUser(): User | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? (JSON.parse(raw) as User) : null;
  } catch {
    return null;
  }
}

export function saveSession(token: string, user: User) {
  localStorage.setItem(KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession() {
  localStorage.removeItem(KEY);
  localStorage.removeItem(USER_KEY);
}

/** Restore + validate the session on app boot. Returns the user or null. */
export async function restoreSession(): Promise<User | null> {
  if (!getToken()) return null;
  try {
    const user = await api.me();
    localStorage.setItem(USER_KEY, JSON.stringify(user));
    return user;
  } catch {
    clearSession();
    return null;
  }
}

export function isAdmin(user: User | null): boolean {
  return user?.role === "admin";
}

export function isDemo(user: User | null): boolean {
  return user?.role === "demo";
}
