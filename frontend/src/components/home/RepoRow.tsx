"use client";

import { useState } from "react";
import Link from "next/link";
import { RotateCcw, Trash2 } from "lucide-react";
import { DeleteRepoDialog } from "@/components/DeleteRepoDialog";
import { StatusBadge } from "@/components/StatusBadge";
import type { Repo } from "@/lib/types";
import { repoSlug } from "@/lib/utils";

interface Props {
  repo: Repo;
  /** The repo is being deleted: the row is collapsed. */
  collapsed: boolean;
  onDelete: (repo: Repo) => Promise<void>;
  onReindex: (repo: Repo) => Promise<void>;
}

const ACTION_CLASS =
  "flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-[10px] text-dm-text-3 transition-colors";

export function RepoRow({ repo, collapsed, onDelete, onReindex }: Props) {
  const [confirming, setConfirming] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const repoPath = repoSlug(repo.git_url);
  const [owner, name] = repoPath.split("/");
  const busy = reindexing || repo.status === "indexing" || repo.status === "pending";

  const handleReindex = async () => {
    setReindexing(true);
    await onReindex(repo);
    setReindexing(false);
  };

  return (
    <li
      inert={collapsed}
      className={`-mx-2.5 grid transition-[grid-template-rows,opacity] duration-[250ms] ease-out ${collapsed ? "grid-rows-[0fr] opacity-0" : "grid-rows-[1fr]"}`}
    >
      <div className={`min-h-0 min-w-0 ${collapsed ? "overflow-hidden" : ""}`}>
        <div className="flex items-center border-t border-dm-border transition-colors hover:bg-dm-surface">
          <Link
            href={`/repos/${repo.id}`}
            className="flex min-w-0 flex-1 flex-wrap items-center gap-x-[18px] gap-y-0.5 px-2.5 py-[13px]"
          >
            <span className="min-w-0 flex-[1_1_190px] break-words">
              <span className="text-dm-text-3">{owner}/</span>
              <b>{name}</b>
            </span>
            {repo.chunk_count > 0 && (
              <span className="text-sm text-dm-text-2">
                {repo.file_count.toLocaleString()} files, {repo.chunk_count.toLocaleString()} code chunks
              </span>
            )}
            <span className="text-sm">
              <StatusBadge status={repo.status} />
            </span>
            {repo.status === "failed" && repo.error && (
              <span className="line-clamp-2 basis-full break-words text-sm text-red-400">{repo.error}</span>
            )}
          </Link>
          <button
            type="button"
            onClick={handleReindex}
            disabled={busy}
            title="Re-index"
            aria-label={`Re-index ${repoPath}`}
            className={`${ACTION_CLASS} hover:bg-dm-elevated hover:text-dm-text-1 disabled:pointer-events-none disabled:opacity-40`}
          >
            <RotateCcw aria-hidden="true" className={`h-4 w-4 ${reindexing ? "animate-spin" : ""}`} />
          </button>
          <button
            type="button"
            onClick={() => setConfirming(true)}
            title="Delete"
            aria-label={`Delete ${repoPath}`}
            className={`${ACTION_CLASS} hover:bg-dm-elevated hover:text-red-400`}
          >
            <Trash2 aria-hidden="true" className="h-4 w-4" />
          </button>
        </div>
      </div>

      {confirming && (
        <DeleteRepoDialog
          repoPath={repoPath}
          onCancel={() => setConfirming(false)}
          onConfirm={() => {
            setConfirming(false);
            void onDelete(repo);
          }}
        />
      )}
    </li>
  );
}
