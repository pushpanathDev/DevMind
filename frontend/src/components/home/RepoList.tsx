"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import type { useRepos } from "@/hooks/useRepos";
import { ApiError } from "@/lib/api";
import type { Repo } from "@/lib/types";
import { RepoCard } from "./RepoCard";

/** The cards of the repos, or why there are none to show. */
export function RepoList({ list }: { list: ReturnType<typeof useRepos> }) {
  const { repos, loading, loadFailed, slow, collapsedIds, deleteError, reload, remove, reindex } = list;
  const router = useRouter();
  const [reindexError, setReindexError] = useState<string | null>(null);

  const handleReindex = async (repo: Repo) => {
    setReindexError(null);
    try {
      await reindex(repo.id);
      router.push(`/repos/${repo.id}`);
    } catch (err) {
      setReindexError(err instanceof ApiError ? err.message : `Could not re-index ${repo.name}. Please try again.`);
    }
  };

  let content: React.ReactNode = null;
  if (loading) {
    content = (
      <p role="status" className="flex items-center gap-3 text-dm-text-2">
        <Loader2 aria-hidden="true" className="h-4 w-4 flex-shrink-0 animate-spin" />
        {slow ? "The server is waking up. This can take a minute…" : "Loading your repositories…"}
      </p>
    );
  } else if (loadFailed && repos.length === 0) {
    content = (
      <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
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
  } else if (repos.length > 0) {
    content = (
      <ul className="grid grid-cols-1 gap-4 min-[700px]:grid-cols-2 min-[1000px]:grid-cols-3">
        {repos.map((repo, index) => (
          <RepoCard
            key={repo.id}
            repo={repo}
            index={index}
            collapsed={collapsedIds.includes(repo.id)}
            onDelete={remove}
            onReindex={handleReindex}
          />
        ))}
      </ul>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      {deleteError && <p role="alert" className="animate-fade-in text-[15px] text-red-400">{deleteError}</p>}
      {reindexError && <p role="alert" className="animate-fade-in text-[15px] text-red-400">{reindexError}</p>}
      {content}
    </div>
  );
}
