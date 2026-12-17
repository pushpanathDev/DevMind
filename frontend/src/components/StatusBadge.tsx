import type { RepoStatus } from "@/lib/types";

const CFG: Record<RepoStatus, { label: string; dot: string; text: string; bg: string; border: string }> = {
  pending:  { label: "Pending",  dot: "bg-zinc-400",                 text: "text-zinc-400", bg: "bg-zinc-500/5",  border: "border-zinc-500/15" },
  indexing: { label: "Indexing", dot: "bg-yellow-400 animate-pulse-soft", text: "text-yellow-400", bg: "bg-yellow-500/5", border: "border-yellow-500/15" },
  ready:    { label: "Ready",    dot: "bg-green-400",                text: "text-green-400", bg: "bg-green-500/5",  border: "border-green-500/15" },
  failed:   { label: "Failed",   dot: "bg-red-400",                  text: "text-red-400",  bg: "bg-red-500/5",   border: "border-red-500/15" },
};

export function StatusBadge({ status }: { status: RepoStatus }) {
  const c = CFG[status];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md border px-1.5 py-0.5 text-[10px] font-medium ${c.bg} ${c.border} ${c.text}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${c.dot}`} />
      {c.label}
    </span>
  );
}
