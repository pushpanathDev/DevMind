"use client";

import { Bot } from "lucide-react";

/* ─── Suggested questions ──────────────────────────────────── */
const SUGGESTED = [
  { q: "How does this project work overall?", emoji: "🗺️" },
  { q: "Where is authentication handled?", emoji: "🔐" },
  { q: "How is error handling done?", emoji: "🛡️" },
  { q: "What are the main entry points?", emoji: "🚪" },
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
      <div className="relative">
        <div className="h-14 w-14 rounded-2xl bg-dm-accent/10 border border-dm-accent/20 flex items-center justify-center">
          <Bot className="h-7 w-7 text-dm-accent" />
        </div>
        <div className="absolute -bottom-1 -right-1 h-5 w-5 rounded-full bg-emerald-500/20 border border-emerald-500/30 flex items-center justify-center">
          <span className="text-[8px] text-emerald-400">✓</span>
        </div>
      </div>

      {/* Heading */}
      <div className="text-center max-w-md space-y-2">
        <h2 className="text-xl font-semibold text-dm-text-1">
          Ask anything about{" "}
          <span className="text-dm-accent font-mono">{short}</span>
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
            className="group flex items-start gap-3 rounded-xl border border-dm-border bg-dm-surface px-4 py-3 text-left transition-all hover:border-dm-border-hover hover:bg-dm-elevated hover:shadow-card"
          >
            <span className="text-base mt-0.5 flex-shrink-0">{emoji}</span>
            <span className="text-[12px] text-dm-text-2 group-hover:text-dm-text-1 leading-snug transition-colors">
              {q}
            </span>
          </button>
        ))}
      </div>

      <p className="text-[10px] text-dm-text-3/40 font-mono">
        Press / to focus · Shift+Enter for newline
      </p>
    </div>
  );
}
