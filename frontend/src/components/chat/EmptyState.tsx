"use client";

import { LogoMark } from "../Logo";

/* ─── Suggested questions ──────────────────────────────────── */
const SUGGESTED = [
  { q: "What does this project do?", emoji: "🗺️" },
  { q: "Where is the main entry point?", emoji: "🚪" },
  { q: "How do the main parts fit together?", emoji: "🧩" },
  { q: "How is this project tested?", emoji: "🧪" },
];

/* ─── Empty state ───────────────────────────────────────────── */
export function EmptyState({
  repoName,
  onSuggest,
}: {
  repoName: string;
  onSuggest: (q: string) => void;
}) {
  const short = repoName.includes("/") ? repoName.split("/")[1] : repoName;
  return (
    <div className="flex flex-col items-center justify-center h-full py-12 gap-8 animate-fade-in px-4">
      {/* Brand mark */}
      <LogoMark className="h-14 w-14" />

      {/* Heading */}
      <div className="text-center max-w-md space-y-2">
        <h2 className="text-xl font-semibold text-dm-text-1">
          Ask anything about{" "}
          <span className="font-mono">{short}</span>
        </h2>
        <p className="text-[13px] text-dm-text-3 leading-relaxed">
          Every answer includes grounded{" "}
          <code className="text-[11px] font-mono text-dm-text-1 bg-dm-elevated rounded px-1.5 py-0.5 border border-dm-border">
            file:line
          </code>{" "}
          citations from your source code.
        </p>
      </div>

      {/* Suggested starters */}
      <div className="grid sm:grid-cols-2 gap-2 w-full max-w-lg">
        {SUGGESTED.map(({ q, emoji }) => (
          <button
            key={q}
            onClick={() => onSuggest(q)}
            className="group flex items-start gap-3 rounded-xl border border-dm-border bg-dm-surface px-4 py-3 text-left transition-all hover:border-dm-border-strong hover:bg-dm-elevated"
          >
            <span className="text-base mt-0.5 flex-shrink-0">{emoji}</span>
            <span className="text-[12px] text-dm-text-2 group-hover:text-dm-text-1 leading-snug transition-colors">
              {q}
            </span>
          </button>
        ))}
      </div>

      <p className="text-[10px] text-dm-text-3 font-mono">
        Press / to focus · Shift+Enter for newline
      </p>
    </div>
  );
}
