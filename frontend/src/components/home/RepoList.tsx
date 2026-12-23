"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import type { useRepos } from "@/hooks/useRepos";
import { ApiError } from "@/lib/api";
import type { Repo } from "@/lib/types";
import { RepoRow } from "./RepoRow";

export function RepoList({ list }: { list: ReturnType<typeof useRepos> }) {
  const { repos, loading, loadFailed, slow, collapsedIds, deleteError, reload, remove, reindex } = list;
  const router = useRouter();
  const [reindexError, setReindexError] = useState<string | null>(null);

  // Repos being deleted no longer count.
  const shownCount = repos.filter((repo) => !collapsedIds.includes(repo.id)).length;

  const handleReindex = async (repo: Repo) => {
    setReindexError(null);
    try {
      await reindex(repo.id);
      router.push(`/repos/${repo.id}`);
    } catch (err) {
      setReindexError(err instanceof ApiError ? err.message : `Could not re-index ${repo.name}. Please try again.`);
    }
  };

  let content: React.ReactNode;
  if (loading) {
    content = (
      <p role="status" className="flex items-center gap-3 border-t border-dm-border py-[13px] text-dm-text-2">
        <Loader2 aria-hidden="true" className="h-4 w-4 flex-shrink-0 animate-spin" />
        {slow ? "The server is waking up. This can take a minute…" : "Loading your repositories…"}
      </p>
    );
  } else if (loadFailed && repos.length === 0) {
    content = (
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-dm-border py-[13px]">
        <p role="alert" className="text-red-400">Could not load your repositories.</p>
        <button
          type="button"
          onClick={reload}
          className="min-h-11 rounded-xl border border-dm-control bg-dm-base px-5 font-semibold transition-colors hover:bg-dm-elevated"
        >
          Try again
        </button>
      </div>
    );
  } else {
    content = (
      <>
        {shownCount === 0 && (
          <p className="border-t border-dm-border py-[13px] text-dm-text-2">
            No repositories yet. Paste a GitHub URL above to add your first one.
          </p>
        )}
        <ul>
          {repos.map((repo) => (
            <RepoRow
              key={repo.id}
              repo={repo}
              collapsed={collapsedIds.includes(repo.id)}
              onDelete={remove}
              onReindex={handleReindex}
            />
          ))}
        </ul>
      </>
    );
  }

  return (
    <section aria-labelledby="my-repos" className="mt-[18px] flex flex-col">
      <div className="flex items-baseline justify-between pb-2">
        <h2 id="my-repos" className="text-lg font-bold tracking-[-0.01em]">Your repositories</h2>
        {shownCount > 0 && (
          <span className="text-sm text-dm-text-3">{shownCount} {shownCount === 1 ? "repo" : "repos"}</span>
        )}
      </div>
      {deleteError && <p role="alert" className="animate-fade-in pb-3 text-[15px] text-red-400">{deleteError}</p>}
      {reindexError && <p role="alert" className="animate-fade-in pb-3 text-[15px] text-red-400">{reindexError}</p>}
      {content}
    </section>
  );
}
