"use client";

import { useState, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight, Loader2, AlertCircle,
  Trash2, RotateCcw, GitBranch,
  Layers, Zap, Search, Clock,
  FileCode2, Hash, ChevronRight, Globe, Sparkles,
  Database,
} from "lucide-react";
import { useRepos } from "@/hooks/useRepos";
import { ApiError } from "@/lib/api";
import type { Repo } from "@/lib/types";
import { AnimatedBackground } from "@/components/AnimatedBackground";
import { StatusBadge } from "@/components/StatusBadge";
import { repoSlug, timeAgo } from "@/lib/utils";

/* ── Animated counter ─────────────────────────────────────── */
function AnimatedNumber({ value }: { value: number }) {
  const [display, setDisplay] = useState(0);
  const prev = useRef(0);
  useEffect(() => {
    const start = prev.current;
    const diff = value - start;
    if (diff === 0) return;
    const t0 = performance.now();
    const dur = 900;
    const tick = (now: number) => {
      const p = Math.min((now - t0) / dur, 1);
      const eased = 1 - Math.pow(1 - p, 4);
      setDisplay(Math.round(start + diff * eased));
      if (p < 1) requestAnimationFrame(tick);
      else prev.current = value;
    };
    requestAnimationFrame(tick);
  }, [value]);
  return <>{display.toLocaleString()}</>;
}

/* ── Repo card ────────────────────────────────────────────── */
interface RepoCardProps {
  repo: Repo;
  /** The repo is being deleted: the card is collapsed. */
  collapsed: boolean;
  onDelete: (repo: Repo) => Promise<void>;
  onReindex: (id: string) => Promise<Repo>;
}

function RepoCard({ repo, collapsed, onDelete, onReindex }: RepoCardProps) {
  const router = useRouter();
  const slug = repoSlug(repo.git_url);
  const [owner, name] = slug.split("/");
  const [showConfirm, setShowConfirm] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const busy = repo.status === "indexing" || repo.status === "pending";

  const handleReindex = async (e: React.MouseEvent) => {
    e.stopPropagation();
    if (busy || reindexing) return;
    setReindexing(true);
    try { await onReindex(repo.id); } catch {}
    setReindexing(false);
    router.push(`/repos/${repo.id}`);
  };

  const handleDeleteConfirmed = () => {
    setShowConfirm(false);
    void onDelete(repo);
  };

  const statusColor = {
    ready:    "bg-emerald-400",
    indexing: "bg-blue-400 animate-pulse",
    pending:  "bg-amber-400 animate-pulse",
    failed:   "bg-red-400",
  }[repo.status] ?? "bg-zinc-400";

  return (
    <>
      {/* Delete confirmation modal */}
      {showConfirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-fade-in">
          <div className="w-full max-w-sm rounded-xl border border-dm-border bg-dm-surface p-6 shadow-2xl animate-scale-in">
            <div className="flex items-center gap-3 mb-4">
              <div className="h-9 w-9 rounded-lg bg-red-500/10 border border-red-500/20 flex items-center justify-center">
                <Trash2 className="h-4 w-4 text-red-400" />
              </div>
              <div>
                <p className="text-[13px] font-semibold text-dm-text-1">Delete repository?</p>
                <p className="text-[11px] text-dm-text-3 font-mono mt-0.5 truncate max-w-[220px]">{slug}</p>
              </div>
            </div>
            <p className="text-[12px] text-dm-text-3 mb-5 leading-relaxed">
              All indexed chunks, embeddings, and conversation history will be permanently removed.
            </p>
            <div className="flex gap-2">
              <button onClick={() => setShowConfirm(false)}
                className="flex-1 rounded-lg border border-dm-border px-3 py-2 text-[12px] font-medium text-dm-text-2 hover:bg-dm-elevated transition-colors">
                Cancel
              </button>
              <button onClick={handleDeleteConfirmed}
                className="flex-1 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-[12px] font-medium text-red-400 hover:bg-red-500/20 transition-colors">
                Delete
              </button>
            </div>
          </div>
        </div>
      )}

      <div className={`grid transition-[grid-template-rows,opacity] duration-[250ms] ease-out motion-reduce:transition-none ${collapsed ? "grid-rows-[0fr] opacity-0 pointer-events-none" : "grid-rows-[1fr] opacity-100"}`}>
      <div className={`min-h-0 ${collapsed ? "overflow-hidden" : ""}`}>
      <div className="pb-2">
        <div
          onClick={() => router.push(`/repos/${repo.id}`)}
          className="group relative rounded-xl border border-dm-border bg-dm-surface transition-all duration-200 cursor-pointer overflow-hidden hover:border-dm-border-hover hover:shadow-card hover:bg-dm-elevated/30"
        >
          {/* Subtle top accent line on hover */}
          <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-dm-accent/0 to-transparent group-hover:via-dm-accent/40 transition-all duration-300" />

          <div className="p-4">
            {/* Top row: icon + name + status + actions */}
            <div className="flex items-start gap-3">
              <div className="h-9 w-9 rounded-lg bg-dm-elevated border border-dm-border flex items-center justify-center flex-shrink-0 group-hover:border-dm-accent/20 transition-colors">
                <GitBranch className="h-4 w-4 text-dm-text-3 group-hover:text-dm-accent transition-colors" />
              </div>

              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-[11px] text-dm-text-3 truncate">{owner}/</span>
                  <span className="text-[13px] font-semibold truncate text-dm-text-1">{name}</span>
                </div>
                <div className="flex items-center gap-2 mt-1">
                  <span className={`h-1.5 w-1.5 rounded-full flex-shrink-0 ${statusColor}`} />
                  <StatusBadge status={repo.status} />
                  {repo.updated_at && (
                    <span className="text-[10px] text-dm-text-3/50 hidden sm:flex items-center gap-1">
                      <Clock className="h-2.5 w-2.5" />{timeAgo(repo.updated_at)}
                    </span>
                  )}
                </div>
              </div>

              {/* Action buttons */}
              <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity flex-shrink-0">
                  <button onClick={handleReindex} title="Re-index"
                    className={`p-1.5 rounded-md transition-colors ${busy || reindexing ? "opacity-30 pointer-events-none" : "text-dm-text-3 hover:text-dm-text-1 hover:bg-dm-elevated"}`}>
                    <RotateCcw className={`h-3.5 w-3.5 ${reindexing ? "animate-spin" : ""}`} />
                  </button>
                  <button onClick={(e) => { e.stopPropagation(); setShowConfirm(true); }} title="Delete"
                    className="p-1.5 rounded-md text-dm-text-3 hover:text-red-400 hover:bg-red-500/10 transition-colors">
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
              </div>
            </div>

            {/* Bottom row: stats */}
            {repo.status !== "failed" && (repo.chunk_count > 0 || repo.file_count > 0) && (
              <div className="mt-3 pt-3 border-t border-dm-border/50 flex items-center gap-4">
                {repo.chunk_count > 0 && (
                  <div className="flex items-center gap-1.5 text-[11px] text-dm-text-3">
                    <Database className="h-3 w-3" />
                    <span className="font-mono tabular-nums">{repo.chunk_count.toLocaleString()}</span>
                    <span>chunks</span>
                  </div>
                )}
                {repo.file_count > 0 && (
                  <div className="flex items-center gap-1.5 text-[11px] text-dm-text-3">
                    <FileCode2 className="h-3 w-3" />
                    <span className="font-mono tabular-nums">{repo.file_count.toLocaleString()}</span>
                    <span>files</span>
                  </div>
                )}
                {(repo.edge_count ?? 0) > 0 && (
                  <div className="flex items-center gap-1.5 text-[11px] text-dm-text-3">
                    <Hash className="h-3 w-3" />
                    <span className="font-mono tabular-nums">{(repo.edge_count ?? 0).toLocaleString()}</span>
                    <span>edges</span>
                  </div>
                )}
                <ChevronRight className="h-3.5 w-3.5 text-dm-text-3/20 ml-auto group-hover:text-dm-text-3/60 group-hover:translate-x-0.5 transition-all" />
              </div>
            )}

            {repo.status === "failed" && repo.error && (
              <div className="mt-3 pt-3 border-t border-red-500/15">
                <p className="text-[11px] text-red-400/70 font-mono truncate">{repo.error}</p>
              </div>
            )}
          </div>
        </div>
      </div>
      </div>
      </div>
    </>
  );
}

/* ── Example repos ────────────────────────────────────────── */
const EXAMPLES = [
  "https://github.com/fastapi/fastapi",
  "https://github.com/vercel/next.js",
  "https://github.com/django/django",
];

/* ── Features ─────────────────────────────────────────────── */
const FEATURES = [
  {
    icon: GitBranch,
    title: "AST-aware chunking",
    desc: "tree-sitter parses every function and class boundary — not arbitrary token windows.",
    accent: "text-blue-400",
    bg: "bg-blue-500/5 border-blue-500/10",
  },
  {
    icon: Layers,
    title: "Hybrid RRF retrieval",
    desc: "Dense embeddings + BM25 fused via Reciprocal Rank Fusion, then cross-encoder reranked.",
    accent: "text-purple-400",
    bg: "bg-purple-500/5 border-purple-500/10",
  },
  {
    icon: Zap,
    title: "Grounded citations",
    desc: "Every answer cites exact file:line ranges directly from your source code.",
    accent: "text-amber-400",
    bg: "bg-amber-500/5 border-amber-500/10",
  },
  {
    icon: Search,
    title: "Search by meaning",
    desc: "Hybrid keyword and semantic search finds code even when your words differ from the code's.",
    accent: "text-cyan-400",
    bg: "bg-cyan-500/5 border-cyan-500/10",
  },
];

/* ── Page ─────────────────────────────────────────────────── */
export default function HomePage() {
  const router = useRouter();
  const [url, setUrl]           = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError]       = useState<string | null>(null);
  const { repos, loading, loadFailed, slow, collapsedIds, deleteError, reload, add, remove, reindex } = useRepos();
  const inputRef = useRef<HTMLInputElement>(null);

  const handleSubmit = async () => {
    const trimmed = url.trim();
    if (!trimmed) { inputRef.current?.focus(); return; }
    setError(null);
    setSubmitting(true);
    try {
      const repo = await add(trimmed);
      router.push(`/repos/${repo.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server. It may be waking up, try again in a minute.");
    } finally {
      setSubmitting(false);
    }
  };

  // Repos being deleted no longer count.
  const shown = repos.filter((r) => !collapsedIds.includes(r.id));
  const totalChunks = shown.reduce((s, r) => s + r.chunk_count, 0);
  const totalFiles  = shown.reduce((s, r) => s + r.file_count, 0);
  const readyCount  = shown.filter((r) => r.status === "ready").length;

  return (
    <main className="relative min-h-screen">
      <AnimatedBackground />
  

      <div className="relative z-10 mx-auto max-w-2xl px-5">

        {/* ── Hero ──────────────────────────────────────── */}
        <section className="pt-20 sm:pt-28 pb-12">
          {/* Eyebrow */}
          <div className="inline-flex items-center gap-2 rounded-full border border-dm-accent/40 bg-dm-accent/5 px-3 py-1 mb-6">
            <Sparkles className="h-3 w-3 text-dm-accent" />
            <span className="text-[11px] font-medium text-dm-accent">Codebase Intelligence</span>
          </div>

          <h1 className="text-4xl sm:text-5xl font-semibold tracking-tight leading-[1.1] text-dm-text-1 mb-5">
            Understand any<br />
            codebase{" "}
            <span className="relative">
              <span className="text-dm-accent">instantly.</span>
              <span className="absolute -bottom-1 left-0 right-0 h-px bg-gradient-to-r from-dm-accent/60 to-transparent" />
            </span>
          </h1>

          <p className="text-[15px] text-dm-text-3 leading-relaxed mb-10 max-w-lg">
            Drop a GitHub URL. DevMind clones it, parses the code with{" "}
            <code className="text-[12px] font-mono text-dm-text-1 bg-dm-elevated rounded px-1.5 py-0.5 border border-dm-border">tree-sitter</code>,
            builds a hybrid retrieval index, and answers with exact{" "}
            <code className="text-[12px] font-mono text-dm-text-1 bg-dm-elevated rounded px-1.5 py-0.5 border border-dm-border">file:line</code> citations.
          </p>

          {/* URL input */}
          <div className="space-y-3">
            <div className={`flex rounded-xl border bg-dm-surface shadow-lg overflow-hidden transition-all duration-200
              ${error ? "border-red-500/40 shadow-red-500/5" : "border-dm-border focus-within:border-dm-accent/50 focus-within:shadow-glow-accent"}`}>
                {/* the below css is for Globe icon */}
              <div className="flex h-12 w-12 flex-shrink-0 items-center justify-center border-r border-dm-border bg-dm-elevated">
                <Globe className="h-4 w-4 text-dm-text-3" />
              </div>
              <input
                ref={inputRef}
                type="url"
                value={url}
                onChange={(e) => { setUrl(e.target.value); setError(null); }}
                onKeyDown={(e) => e.key === "Enter" && handleSubmit()}
                placeholder="https://github.com/owner/repository"
                className="flex-1 bg-transparent px-3 h-12 text-[13px] font-mono text-dm-text-1 placeholder-dm-text-3/50 focus:outline-none"
                disabled={submitting}
              />
              <button
                onClick={handleSubmit}
                disabled={submitting || !url.trim()}
                className="flex h-12 items-center gap-2 bg-dm-accent hover:bg-dm-accent-hover px-5 text-[13px] font-semibold text-white disabled:opacity-30 transition-colors flex-shrink-0"
              >
                {submitting
                  ? <Loader2 className="h-4 w-4 animate-spin" />
                  : <><span className="hidden sm:inline">Analyze</span><ArrowRight className="h-4 w-4" /></>
                }
              </button>
            </div>

            {error && (
              <div className="flex items-center gap-2 rounded-lg border border-red-500/20 bg-red-500/5 px-3 py-2.5 text-[12px] text-red-400 animate-fade-up">
                <AlertCircle className="h-3.5 w-3.5 flex-shrink-0" />{error}
              </div>
            )}

            {/* Example repos */}
            <div className="flex items-center gap-4 flex-wrap">
              <span className="text-[10px] text-dm-text-3/50 uppercase tracking-wider">Try:</span>
              {EXAMPLES.map((ex) => (
                <button key={ex} onClick={() => { setUrl(ex); setError(null); setTimeout(() => handleSubmit(), 0); }}
                  className="text-[11px] font-mono text-dm-text-3 hover:text-dm-accent transition-colors px-2 py-0.5 rounded border border-dm-border hover:border-dm-accent/30 bg-dm-elevated">
                  {repoSlug(ex)}
                </button>
              ))}
            </div>
          </div>
        </section>

        {/* ── Stats row ─────────────────────────────────── */}
        {shown.length > 0 && (
          <section className="pb-10">
            <div className="grid grid-cols-4 gap-2.5">
              {[
                { label: "Repos", value: shown.length,  icon: GitBranch },
                { label: "Chunks", value: totalChunks,  icon: Database },
                { label: "Files",  value: totalFiles,   icon: FileCode2 },
                { label: "Ready",  value: readyCount,   icon: Zap },
              ].map((s) => (
                <div key={s.label} className="rounded-xl border border-dm-border bg-dm-surface px-3 py-4 text-center group hover:border-dm-border-hover transition-colors">
                  <s.icon className="h-3.5 w-3.5 text-dm-text-3/50 mx-auto mb-2" />
                  <p className="text-xl font-bold text-dm-text-1 tabular-nums font-mono leading-none">
                    <AnimatedNumber value={s.value} />
                  </p>
                  <p className="text-[10px] text-dm-text-3/70 mt-1.5 uppercase tracking-wider">{s.label}</p>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* ── Repo list ─────────────────────────────────── */}
        <section className="pb-14">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-[11px] font-semibold uppercase tracking-widest text-dm-text-3">
              Repositories
            </h2>
            {!loading && shown.length > 0 && (
              <span className="text-[11px] font-mono text-dm-text-3/50">{shown.length} indexed</span>
            )}
          </div>

          {deleteError && (
            <div className="flex items-center gap-2 rounded-lg border border-red-500/20 bg-red-500/5 px-3 py-2.5 mb-3 text-[12px] text-red-400 animate-fade-up">
              <AlertCircle className="h-3.5 w-3.5 flex-shrink-0" />{deleteError}
            </div>
          )}

          {loading ? (
            <div className="flex items-center justify-center py-16 text-dm-text-3 gap-2">
              <Loader2 className="h-4 w-4 animate-spin" />
              {slow && <span className="text-[13px]">The server is waking up. This can take a minute…</span>}
            </div>
          ) : loadFailed && repos.length === 0 ? (
            <div className="rounded-xl border border-dashed border-red-500/20 py-16 text-center">
              <AlertCircle className="h-5 w-5 text-red-400 mx-auto mb-3" />
              <p className="text-[14px] font-medium text-dm-text-2 mb-3">Could not load your repositories</p>
              <button onClick={reload}
                className="inline-flex items-center gap-1.5 rounded-lg border border-dm-border px-3 py-1.5 text-[12px] font-medium text-dm-text-2 hover:bg-dm-elevated transition-colors">
                <RotateCcw className="h-3 w-3" /> Try again
              </button>
            </div>
          ) : (
            <>
              {shown.length === 0 && (
                <div className="rounded-xl border border-dashed border-dm-border py-16 text-center">
                  <div className="h-12 w-12 rounded-xl bg-dm-elevated border border-dm-border flex items-center justify-center mx-auto mb-4">
                    <GitBranch className="h-5 w-5 text-dm-text-3/50" />
                  </div>
                  <p className="text-[14px] font-medium text-dm-text-2 mb-1">No repositories yet</p>
                  <p className="text-[12px] text-dm-text-3/60">Paste a GitHub URL above to index your first codebase</p>
                </div>
              )}
              {/* Each card has 8px of padding below it, so the last one is pulled back up. */}
              <div className="-mb-2">
                {repos.map((r) => (
                  <RepoCard key={r.id} repo={r} collapsed={collapsedIds.includes(r.id)} onDelete={remove} onReindex={reindex} />
                ))}
              </div>
            </>
          )}
        </section>

        {/* ── Features ──────────────────────────────────── */}
        <section className="pb-14">
          <div className="flex items-center gap-3 mb-5">
            <h2 className="text-[11px] font-semibold uppercase tracking-widest text-dm-text-3">How it works</h2>
            <div className="flex-1 h-px bg-dm-border" />
          </div>
          <div className="grid sm:grid-cols-2 gap-2.5">
            {FEATURES.map((f) => (
              <div key={f.title}
                className={`rounded-xl border p-4 transition-all hover:shadow-card hover:-translate-y-px ${f.bg}`}>
                <div className={`inline-flex h-7 w-7 items-center justify-center rounded-lg bg-dm-base/60 border border-dm-border mb-3`}>
                  <f.icon className={`h-3.5 w-3.5 ${f.accent}`} />
                </div>
                <h3 className="text-[13px] font-semibold text-dm-text-1 mb-1">{f.title}</h3>
                <p className="text-[12px] text-dm-text-3 leading-relaxed">{f.desc}</p>
              </div>
            ))}
          </div>
        </section>

      </div>
    </main>
  );
}
