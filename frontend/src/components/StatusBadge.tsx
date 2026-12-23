import type { RepoStatus } from "@/lib/types";

const STATUS: Record<RepoStatus, { label: string; dot: string }> = {
  pending:  { label: "Pending",  dot: "bg-dm-text-3" },
  indexing: { label: "Indexing", dot: "bg-dm-accent-2 animate-pulse-soft" },
  ready:    { label: "Ready",    dot: "bg-dm-accent" },
  failed:   { label: "Failed",   dot: "bg-red-400" },
};

export function StatusBadge({ status }: { status: RepoStatus }) {
  const { label, dot } = STATUS[status];
  return (
    <span className="inline-flex flex-shrink-0 items-center gap-2">
      <span aria-hidden="true" className={`h-[7px] w-[7px] rounded-full ${dot}`} />
      {label}
    </span>
  );
}
