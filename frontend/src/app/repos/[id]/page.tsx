"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  ExternalLink,
  Loader2,
  Trash2,
  RotateCcw,
  Menu,
} from "lucide-react";
import { useConversations } from "@/hooks/useConversations";
import { useRepoStatus } from "@/hooks/useRepoStatus";
import { ChatInterface } from "@/components/ChatInterface";
import { ConversationSidebar } from "@/components/ConversationSidebar";
import { Header } from "@/components/Header";
import { FailedScreen } from "@/components/repo/FailedScreen";
import { IndexingScreen } from "@/components/repo/IndexingScreen";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError } from "@/lib/api";
import { repoSlug } from "@/lib/utils";

/** Everything except the chat: a page with the header and the glow. */
function RepoShell({ note, children }: { note?: string; children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col bg-glow-reading leading-[1.55]">
      <Header note={note} />
      {children}
    </div>
  );
}

export default function RepoPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();

  const { repo, error, notFound, activeStep, counts, refresh, reindex, remove } = useRepoStatus(id);
  const conversations = useConversations(id);
  const [deleting, setDeleting] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const [reindexError, setReindexError] = useState<string | null>(null);
  /** Indexing was seen in this visit: its result is shown before the chat. */
  const [sawIndexing, setSawIndexing] = useState(false);
  const [confirmDel, setConfirmDel] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const status = repo?.status;
  useEffect(() => {
    if (status === "pending" || status === "indexing") setSawIndexing(true);
  }, [status]);

  if (notFound || error) {
    return (
      <RepoShell>
        <main className="flex flex-1 flex-col items-start gap-6 px-page pb-11 pt-[clamp(24px,4vw,60px)]">
          <h1 className="text-[clamp(40px,5.8vw,84px)] font-bold leading-[.98] tracking-[-0.045em]">
            {notFound ? "Repo not found" : "Could not open this repo"}
          </h1>
          <p role="alert" className="text-lg text-dm-text-2">
            {notFound ? "It may have been deleted." : error}
          </p>
          <div className="flex flex-wrap items-center gap-x-6 gap-y-3.5">
            {!notFound && (
              <button
                type="button"
                onClick={refresh}
                className="min-h-12 rounded-xl bg-dm-accent px-[22px] font-bold text-dm-base transition-opacity hover:opacity-90"
              >
                Try again
              </button>
            )}
            <Link href="/" className="flex min-h-12 items-center font-semibold transition-colors hover:text-dm-accent">
              Back to your repositories
            </Link>
          </div>
        </main>
      </RepoShell>
    );
  }

  if (!repo) {
    return (
      <RepoShell>
        <main className="flex flex-1 items-center justify-center gap-3 px-page pb-11 text-dm-text-2">
          <Loader2 aria-hidden="true" className="h-5 w-5 animate-spin" />
          <p role="status">Opening the repo…</p>
        </main>
      </RepoShell>
    );
  }

  const repoPath = repoSlug(repo.git_url);

  const handleDelete = async () => {
    if (!confirmDel) { setConfirmDel(true); return; }
    setDeleting(true);
    try { await remove(); router.push("/"); } catch { setDeleting(false); setConfirmDel(false); }
  };

  const handleReindex = async () => {
    setReindexing(true);
    setReindexError(null);
    try {
      await reindex();
    } catch (err) {
      setReindexError(err instanceof ApiError ? err.message : "Could not reach the server. Please try again.");
    } finally {
      setReindexing(false);
    }
  };

  if (repo.status === "failed") {
    return (
      <RepoShell>
        <FailedScreen repo={repo} reindexing={reindexing} reindexError={reindexError} onReindex={handleReindex} />
      </RepoShell>
    );
  }

  if (repo.status !== "ready" || sawIndexing) {
    return (
      <RepoShell note={repo.status === "ready" ? undefined : "You can leave this page. Reading continues."}>
        <IndexingScreen
          repo={repo}
          activeStep={activeStep}
          counts={counts}
          onOpenChat={() => setSawIndexing(false)}
        />
      </RepoShell>
    );
  }

  return (
    <div className="flex h-dvh flex-col">
      <Header />
      {/* Repo bar */}
      <div className="border-y border-dm-border px-4 sm:px-5 py-2 flex items-center justify-between gap-3 flex-shrink-0 bg-dm-base">
        <div className="flex items-center gap-2.5 min-w-0">
          <button onClick={() => router.push("/")} className="flex-shrink-0 p-1 rounded-md text-dm-text-3 hover:text-dm-text-1 transition-colors" title="Back">
            <ArrowLeft className="h-3.5 w-3.5" />
          </button>
          <div className="min-w-0">
            <h1 className="text-[13px] font-medium text-dm-text-1 truncate">{repoPath}</h1>
            <div className="mt-0.5 flex items-center gap-2 text-[13px] text-dm-text-3">
              <StatusBadge status={repo.status} />
              {repo.chunk_count > 0 && <span className="hidden sm:inline">{repo.chunk_count.toLocaleString()} chunks</span>}
              {repo.file_count > 0 && <span className="hidden sm:inline">{repo.file_count.toLocaleString()} files</span>}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-1 flex-shrink-0">
          <button onClick={handleReindex} disabled={reindexing} title="Re-index"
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

      {reindexError && (
        <p role="alert" className="border-b border-dm-border px-4 py-2 text-sm text-red-400 sm:px-5">{reindexError}</p>
      )}

      {/* Body */}
      <div className="flex min-h-0 flex-1 flex-col animate-fade-in">
        {/* Tab bar */}
        <div className="flex items-center justify-between border-b border-dm-border px-4 sm:px-5 py-1 flex-shrink-0 bg-dm-base">
          <div className="flex items-center gap-2">
            <button onClick={() => setSidebarOpen(true)} className="lg:hidden p-1 rounded-md text-dm-text-3 hover:text-dm-text-1 transition-colors">
              <Menu className="h-3.5 w-3.5" />
            </button>
          </div>
          <span className="hidden text-[13px] text-dm-text-3 sm:inline">
            {repo.chunk_count.toLocaleString()} chunks · {repo.file_count.toLocaleString()} files
          </span>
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
    </div>
  );
}
