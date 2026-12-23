"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Loader2 } from "lucide-react";
import { useRepoStatus } from "@/hooks/useRepoStatus";
import { Header } from "@/components/Header";
import { FailedScreen } from "@/components/repo/FailedScreen";
import { IndexingScreen } from "@/components/repo/IndexingScreen";
import { Workspace } from "@/components/workspace/Workspace";
import { ApiError } from "@/lib/api";

/** Every state except the ready repo: a page with the header and the glow. */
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

  const { repo, error, notFound, activeStep, counts, refresh, reindex, remove } = useRepoStatus(id);
  const [reindexing, setReindexing] = useState(false);
  const [reindexError, setReindexError] = useState<string | null>(null);
  /** Indexing was seen in this visit: its result is shown before the chat. */
  const [sawIndexing, setSawIndexing] = useState(false);

  const status = repo?.status;
  useEffect(() => {
    if (status === "pending" || status === "indexing") setSawIndexing(true);
  }, [status]);

  if (notFound || (error && !repo)) {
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
                className="min-h-12 rounded-xl bg-dm-text-1 px-[22px] font-bold text-dm-base transition-opacity hover:opacity-90"
              >
                Try again
              </button>
            )}
            <Link href="/" className="flex min-h-12 items-center font-semibold transition-colors hover:text-dm-text-2">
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

  return <Workspace repo={repo} onReindex={reindex} onDelete={remove} />;
}
