"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  ExternalLink,
  AlertCircle,
  Loader2,
  CheckCircle2,
  XCircle,
  RefreshCw,
  Cpu,
  Trash2,
  RotateCcw,
  Menu,
} from "lucide-react";
import { useConversations } from "@/hooks/useConversations";
import { useRepoStatus } from "@/hooks/useRepoStatus";
import { StatusBadge } from "@/components/StatusBadge";
import { ChatInterface } from "@/components/ChatInterface";
import { repoSlug } from "@/lib/utils";
import { AnimatedBackground } from "@/components/AnimatedBackground";
import { ConversationSidebar } from "@/components/ConversationSidebar";

/** Same order as the step index from useRepoStatus. */
const STEPS = [
  { label: "Clone", sub: "git clone" },
  { label: "Parse", sub: "read files" },
  { label: "Chunk", sub: "tree-sitter" },
  { label: "Embed", sub: "embedding API" },
  { label: "Index", sub: "pgvector" },
];

function IndexingScreen({ activeStep }: { activeStep: number }) {
  return (
    <div className="flex flex-col items-center justify-center min-h-[60vh] gap-8 px-4 py-16">
      <AnimatedBackground subtle />
      <Cpu className="h-8 w-8 text-dm-accent animate-pulse-soft relative z-10" />

      <div className="relative z-10 flex items-center gap-0 flex-wrap justify-center">
        {STEPS.map((step, i) => {
          const done = i < activeStep;
          const current = i === activeStep;
          return (
            <div key={step.label} className="flex items-center">
              <div className={`flex flex-col items-center gap-1 px-3 sm:px-4 transition-all duration-500 ${current ? "scale-105" : done ? "opacity-60" : "opacity-25"}`}>
                <div className={`h-8 w-8 rounded-md flex items-center justify-center border transition-all ${
                  done ? "bg-green-500/10 border-green-500/30 text-green-400"
                  : current ? "bg-dm-accent-subtle border-dm-accent/40 text-dm-accent animate-pulse-soft"
                  : "bg-dm-elevated border-dm-border text-dm-text-3"
                }`}>
                  {done ? <CheckCircle2 className="h-3.5 w-3.5" /> : current ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <span className="text-[10px] font-mono font-bold">{i + 1}</span>}
                </div>
                <span className={`text-[11px] font-medium ${current ? "text-dm-accent" : done ? "text-green-400/70" : "text-dm-text-3"}`}>{step.label}</span>
                <span className="text-[9px] text-dm-text-3/50">{step.sub}</span>
              </div>
              {i < STEPS.length - 1 && (
                <div className={`h-px w-6 sm:w-8 transition-all duration-500 ${i < activeStep ? "bg-green-500/30" : "bg-dm-border"}`} />
              )}
            </div>
          );
        })}
      </div>

      <div className="relative z-10 text-center">
        <p className="text-[13px] font-medium text-dm-text-1">Indexing your repository…</p>
        <p className="text-[11px] text-dm-text-3 mt-1">Usually takes a few minutes, longer for large repositories</p>
      </div>
    </div>
  );
}

function FailedScreen({ error }: { error: string }) {
  return (
    <div className="flex flex-col items-center justify-center min-h-[60vh] gap-4 px-4">
      <XCircle className="h-8 w-8 text-red-400" />
      <div className="max-w-lg text-center">
        <h3 className="text-[14px] font-medium text-red-400 mb-2">Indexing failed</h3>
        {error && <pre className="text-left text-[11px] font-mono text-red-400/70 bg-red-500/5 border border-red-500/15 rounded-md px-3 py-2 overflow-x-auto whitespace-pre-wrap break-all">{error}</pre>}
      </div>
    </div>
  );
}

function PendingScreen() {
  return (
    <div className="flex flex-col items-center justify-center min-h-[60vh] gap-3">
      <Loader2 className="h-6 w-6 text-dm-text-3 animate-spin" />
      <p className="text-[13px] text-dm-text-3">Queued — starting shortly…</p>
    </div>
  );
}

export default function RepoPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();

  const { repo, error, notFound, activeStep, refresh, reindex, remove } = useRepoStatus(id);
  const conversations = useConversations(id);
  const [deleting, setDeleting] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const [confirmDel, setConfirmDel] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  if (notFound) {
    return (
      <div className="flex flex-col items-center justify-center py-32 gap-3 text-center">
        <p className="text-[13px] text-dm-text-2">Repository not found.</p>
        <Link href="/" className="text-[12px] text-dm-accent hover:underline">← Back home</Link>
      </div>
    );
  }

  if (error) {
    return (
      <div className="mx-auto max-w-md px-4 py-20 text-center">
        <AlertCircle className="h-6 w-6 text-red-400 mx-auto mb-3" />
        <p className="text-[13px] text-red-400 mb-3">{error}</p>
        <button onClick={refresh} className="text-[12px] text-dm-text-3 hover:text-dm-text-1 transition-colors flex items-center gap-1 mx-auto">
          <RefreshCw className="h-3 w-3" /> Retry
        </button>
      </div>
    );
  }

  if (!repo) {
    return (
      <div className="flex items-center justify-center py-32 text-dm-text-3 gap-2">
        <Loader2 className="h-4 w-4 animate-spin" />
        <span className="text-[13px]">Loading…</span>
      </div>
    );
  }

  const repoPath = repoSlug(repo.git_url);
  const isReady = repo.status === "ready";

  const handleDelete = async () => {
    if (!confirmDel) { setConfirmDel(true); return; }
    setDeleting(true);
    try { await remove(); router.push("/"); } catch { setDeleting(false); setConfirmDel(false); }
  };

  const handleReindex = async () => {
    setReindexing(true);
    try { await reindex(); } finally { setReindexing(false); }
  };

  return (
    <div className={`relative flex flex-col ${isReady ? "h-[calc(100vh-3rem)]" : "min-h-screen"}`}>
      {isReady && <AnimatedBackground subtle />}
      {/* Header */}
      <div className="relative z-10 border-b border-dm-border px-4 sm:px-5 py-2 flex items-center justify-between gap-3 flex-shrink-0 bg-dm-base">
        <div className="flex items-center gap-2.5 min-w-0">
          <button onClick={() => router.push("/")} className="flex-shrink-0 p-1 rounded-md text-dm-text-3 hover:text-dm-text-1 transition-colors" title="Back">
            <ArrowLeft className="h-3.5 w-3.5" />
          </button>
          <div className="min-w-0">
            <h1 className="text-[13px] font-medium text-dm-text-1 truncate">{repoPath}</h1>
            <div className="flex items-center gap-2 mt-0.5">
              <StatusBadge status={repo.status} />
              {repo.chunk_count > 0 && <span className="hidden sm:inline text-[10px] text-dm-text-3">{repo.chunk_count.toLocaleString()} chunks</span>}
              {repo.file_count > 0 && <span className="hidden sm:inline text-[10px] text-dm-text-3">{repo.file_count.toLocaleString()} files</span>}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-1 flex-shrink-0">
          <button onClick={handleReindex} disabled={reindexing || repo.status === "indexing" || repo.status === "pending"} title="Re-index"
            className="p-1.5 rounded-md text-dm-text-3 hover:text-dm-text-1 hover:bg-dm-elevated disabled:opacity-30 transition-colors">
            <RotateCcw className={`h-3.5 w-3.5 ${reindexing ? "animate-spin" : ""}`} />
          </button>
          <button onClick={handleDelete} disabled={deleting} title={confirmDel ? "Click to confirm" : "Delete"} onBlur={() => setConfirmDel(false)}
            className={`p-1.5 rounded-md transition-colors disabled:opacity-30 ${confirmDel ? "text-red-400 bg-red-500/10" : "text-dm-text-3 hover:text-red-400 hover:bg-red-500/5"}`}>
            {deleting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
          </button>
          <a href={repo.git_url} target="_blank" rel="noreferrer" className="hidden sm:block p-1.5 rounded-md text-dm-text-3 hover:text-dm-text-1 transition-colors" title="GitHub">
            <ExternalLink className="h-3.5 w-3.5" />
          </a>
        </div>
      </div>

      {/* Body */}
      <div className="relative z-10 flex-1 overflow-hidden">
        {repo.status === "pending" && <PendingScreen />}
        {repo.status === "indexing" && <IndexingScreen activeStep={activeStep} />}
        {repo.status === "failed" && <FailedScreen error={repo.error} />}

        {repo.status === "ready" && (
          <div className="h-full flex flex-col animate-fade-in">
            {/* Tab bar */}
            <div className="flex items-center justify-between border-b border-dm-border px-4 sm:px-5 py-1 flex-shrink-0 bg-dm-base">
              <div className="flex items-center gap-2">
                <button onClick={() => setSidebarOpen(true)} className="lg:hidden p-1 rounded-md text-dm-text-3 hover:text-dm-text-1 transition-colors">
                  <Menu className="h-3.5 w-3.5" />
                </button>
              </div>
              <div className="flex items-center gap-1.5 text-[10px] text-dm-text-3">
                <CheckCircle2 className="h-3 w-3 text-green-400" />
                <span className="hidden sm:inline">{repo.chunk_count.toLocaleString()} chunks · {repo.file_count.toLocaleString()} files</span>
              </div>
            </div>

            <div className="flex-1 overflow-hidden flex">
              <ConversationSidebar
                conversations={conversations.conversations}
                activeId={conversations.activeId}
                onSelect={conversations.open}
                onNew={conversations.startNew}
                onDelete={conversations.remove}
                onRename={conversations.rename}
                mobileOpen={sidebarOpen}
                onMobileClose={() => setSidebarOpen(false)}
              />
              <div className="flex-1 overflow-hidden">
                {conversations.loading ? (
                  <div className="flex items-center justify-center h-full text-dm-text-3 gap-2">
                    <Loader2 className="h-4 w-4 animate-spin" /><span className="text-[13px]">Loading…</span>
                  </div>
                ) : (
                  <ChatInterface
                    key={conversations.chatKey}
                    repoId={repo.id}
                    repoName={repoPath}
                    conversationId={conversations.activeId ?? undefined}
                    loadedConversation={conversations.loaded ?? undefined}
                    onConversationCreated={conversations.addCreated}
                    onMessagesSaved={conversations.refresh}
                  />
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
