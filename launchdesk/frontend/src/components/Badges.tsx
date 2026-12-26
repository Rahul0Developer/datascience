import { PRIORITY_COLORS, STATUS_LABELS } from "@/lib/ui";

export function PriorityBadge({ priority }: { priority: string }) {
  const c = PRIORITY_COLORS[priority] ?? "#64748b";
  return (
    <span
      className="badge"
      style={{ backgroundColor: `${c}22`, color: c, border: `1px solid ${c}55` }}
    >
      {priority}
    </span>
  );
}

const STATUS_STYLE: Record<string, string> = {
  backlog: "bg-slate-500/20 text-slate-300",
  todo: "bg-sky-500/20 text-sky-300",
  in_progress: "bg-indigo-500/20 text-indigo-300",
  review: "bg-amber-500/20 text-amber-300",
  done: "bg-emerald-500/20 text-emerald-300",
};

export function StatusBadge({ status }: { status: string }) {
  return (
    <span className={`badge ${STATUS_STYLE[status] ?? "bg-slate-500/20 text-slate-300"}`}>
      {STATUS_LABELS[status] ?? status}
    </span>
  );
}

const REQUEST_STYLE: Record<string, string> = {
  new: "bg-sky-500/20 text-sky-300",
  under_review: "bg-amber-500/20 text-amber-300",
  planned: "bg-violet-500/20 text-violet-300",
  approved: "bg-emerald-500/20 text-emerald-300",
  rejected: "bg-rose-500/20 text-rose-300",
};

export function RequestBadge({ status }: { status: string }) {
  const labels: Record<string, string> = {
    new: "New",
    under_review: "Under Review",
    planned: "Plan Ready",
    approved: "Approved",
    rejected: "Rejected",
  };
  return (
    <span className={`badge ${REQUEST_STYLE[status] ?? "bg-slate-500/20 text-slate-300"}`}>
      {labels[status] ?? status}
    </span>
  );
}

export function Progress({ value }: { value: number }) {
  const v = Math.max(0, Math.min(100, value));
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-edge">
      <div
        className={`h-full rounded-full ${v >= 100 ? "bg-emerald-500" : "bg-indigo-500"}`}
        style={{ width: `${v}%` }}
      />
    </div>
  );
}
