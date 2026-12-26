// LaunchDesk API client — talks to the FastAPI backend.
const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export type User = { id: number; email: string; name: string; role: string };
export type Req = {
  id: number; client_name: string; client_email: string; company: string;
  budget_range: string; description: string; status: string; created_at: string;
  has_plan: boolean; project_id: number | null;
};
export type PlanTask = {
  title: string; description: string; acceptance_criteria: string;
  priority: string; milestone: string; estimate_hours: number;
};
export type Plan = {
  summary: string; model_used: string; approved: boolean;
  milestones: string[]; tasks: PlanTask[];
};
export type Project = {
  id: number; name: string; description: string; client: string;
  progress: number; created_at: string; task_count: number; done_count: number;
};
export type Task = {
  id: number; project_id: number; milestone_id: number | null; title: string;
  description: string; acceptance_criteria: string; status: string; priority: string;
  assignee_id: number | null; estimate_hours: number; due_date: string | null;
  order_index: number; updated_at: string;
};
export type Stats = {
  total_projects: number; active_projects: number; pending_requests: number;
  total_tasks: number; done_tasks: number; overdue_tasks: number;
  completion_rate: number; workload: { user: string; open_tasks: number; open_hours: number }[];
  status_breakdown: Record<string, number>;
  recent_activity: { id: number; actor_email: string; action: string; entity_type: string; detail: string; created_at: string }[];
};

function token(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("ld_token");
}

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init.headers as Record<string, string>),
  };
  const t = token();
  if (t) headers.Authorization = `Bearer ${t}`;
  const res = await fetch(`${API}${path}`, { ...init, headers, cache: "no-store" });
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error((body as any)?.detail?.[0]?.msg || (body as any)?.detail || `HTTP ${res.status}`);
  return body as T;
}

export const api = {
  // auth
  register: (b: object) => req<{ access_token: string; user: User }>("/api/auth/register", { method: "POST", body: JSON.stringify(b) }),
  login: (email: string, password: string) => req<{ access_token: string; user: User }>("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  demoLogin: () => req<{ access_token: string; user: User }>("/api/demo/login", { method: "POST", body: JSON.stringify({ email: "demo@launchdesk.dev", password: "demo123456" }) }),
  me: () => req<User>("/api/auth/me"),
  logout: () => typeof window !== "undefined" && localStorage.removeItem("ld_token"),

  // requests + AI plans
  listRequests: () => req<Req[]>("/api/requests"),
  createRequest: (b: object) => req<Req>("/api/requests", { method: "POST", body: JSON.stringify(b) }),
  /** Public intake form — no auth required. */
  publicCreateRequest: async (b: object): Promise<Req> => {
    const res = await fetch(`${API}/api/public/requests`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(b),
      cache: "no-store",
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error((body as any)?.detail?.[0]?.msg || (body as any)?.detail || `HTTP ${res.status}`);
    return body as Req;
  },
  generatePlan: (id: number) => req<Plan>(`/api/requests/${id}/generate-plan`, { method: "POST" }),
  getPlan: (id: number) => req<Plan>(`/api/requests/${id}/plan`),
  approvePlan: (id: number) => req<{ project_id: number; tasks_created: number }>(`/api/requests/${id}/approve`, { method: "POST" }),
  rejectRequest: (id: number) => req<Req>(`/api/requests/${id}/reject`, { method: "POST" }),

  // projects & tasks
  listProjects: () => req<Project[]>("/api/projects"),
  getProject: (id: number) => req<{ project: Project; milestones: { id: number; name: string; order_index: number; completed: boolean }[]; tasks: Task[] }>(`/api/projects/${id}`),
  createProject: (b: object) => req<Project>("/api/projects", { method: "POST", body: JSON.stringify(b) }),
  updateTask: (id: number, b: object) => req<Task>(`/api/tasks/${id}`, { method: "PATCH", body: JSON.stringify(b) }),
  createTask: (pid: number, b: object) => req<Task>(`/api/projects/${pid}/tasks`, { method: "POST", body: JSON.stringify(b) }),
  deleteTask: (id: number) => req<void>(`/api/tasks/${id}`, { method: "DELETE" }),
  comments: (tid: number) => req<{ id: number; body: string; author_id: number; created_at: string }[]>(`/api/tasks/${tid}/comments`),
  addComment: (tid: number, body: string) => req(`/api/tasks/${tid}/comments`, { method: "POST", body: JSON.stringify({ body }) }),

  // dashboard / admin
  stats: () => req<Stats>("/api/dashboard/stats"),
  audit: () => req<any[]>("/api/audit?limit=100"),
  webhooks: () => req<any[]>("/api/webhooks"),
  createWebhook: (url: string, events: string) => req<any>("/api/webhooks", { method: "POST", body: JSON.stringify({ url, events }) }),
  deleteWebhook: (id: number) => req<void>(`/api/webhooks/${id}`, { method: "DELETE" }),
  deliveries: () => req<any[]>("/api/webhooks/deliveries?limit=100"),
  retryDelivery: (id: number) => req<any>(`/api/webhooks/deliveries/${id}/retry`, { method: "POST" }),
};
