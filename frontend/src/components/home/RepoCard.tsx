"use client";

import { useState } from "react";
import Link from "next/link";
import { RotateCcw, Trash2 } from "lucide-react";
import { DeleteRepoDialog } from "@/components/DeleteRepoDialog";
import { PendingLink } from "@/components/PendingLink";
import { StatusBadge } from "@/components/StatusBadge";
import { type MenuItem, RowMenu } from "@/components/workspace/RowMenu";
import type { Repo } from "@/lib/types";
import { repoSlug } from "@/lib/utils";

/** The soft corner of a card, in the order of the list: blue, coral, rose. */
const CORNERS = ["bg-card-blue", "bg-card-coral", "bg-card-rose"];

interface Props {
  repo: Repo;
  /** Place in the list. */
  index: number;
  /** The repo is being deleted: the card fades out. */
  collapsed: boolean;
  onDelete: (repo: Repo) => Promise<void>;
  onReindex: (repo: Repo) => Promise<void>;
}

export function RepoCard({ repo, index, collapsed, onDelete, onReindex }: Props) {
  const [confirming, setConfirming] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const repoPath = repoSlug(repo.git_url);
  const [owner, name] = repoPath.split("/");
  const busy = reindexing || repo.status === "indexing" || repo.status === "pending";
  const showError = Boolean(repo.error) && (repo.status === "failed" || repo.status === "ready");
  const showQuestion = Boolean(repo.last_chat_title) && repo.last_chat_title !== "New Conversation";

  const handleReindex = async () => {
    setReindexing(true);
    await onReindex(repo);
    setReindexing(false);
  };

  const items: MenuItem[] = [];
  if (!busy) items.push({ label: "Re-index", icon: RotateCcw, onSelect: handleReindex });
  items.push({ label: "Delete", icon: Trash2, danger: true, onSelect: () => setConfirming(true) });

  return (
    <li
      inert={collapsed}
      className={`relative flex min-h-[214px] min-w-0 flex-col rounded-[14px] border border-[#262c36] bg-[#101319] px-[22px] py-5 transition-[opacity,transform,border-color] duration-[250ms] ease-out hover:border-[#465065] ${CORNERS[index % CORNERS.length]} ${collapsed ? "scale-95 opacity-0" : ""}`}
    >
      {/* The link reaches over the whole card. The menu sits above it. */}
      <Link
        href={`/repos/${repo.id}`}
        prefetch
        className="flex flex-col pr-9 after:absolute after:inset-0 after:rounded-[14px] focus-visible:outline-none focus-visible:after:outline focus-visible:after:outline-2 focus-visible:after:outline-offset-2 focus-visible:after:outline-dm-accent"
      >
        <span className="break-words text-sm text-dm-text-2">{owner}</span>
        <span className="break-words text-[26px] font-bold leading-[1.2] tracking-[-0.025em]">{name}</span>
        <span className="absolute right-14 top-5">
          <PendingLink label="Opening…" />
        </span>
      </Link>
      <div className="absolute right-1.5 top-1.5">
        <RowMenu label={`Actions for ${repoPath}`} items={items} />
      </div>

      {repo.chunk_count > 0 && (
        <span className="mt-1.5 text-sm text-dm-text-2">
          {repo.file_count.toLocaleString()} {repo.file_count === 1 ? "file" : "files"}
        </span>
      )}
      {(reindexing || repo.status !== "ready") && (
        <span className="mt-1.5 text-sm text-dm-text-2">
          <StatusBadge status={reindexing ? "indexing" : repo.status} />
        </span>
      )}
      {showError && (
        <p title={repo.error} className="mt-2 line-clamp-4 break-words text-sm text-red-400">{repo.error}</p>
      )}

      {showQuestion && (
        <div className="mt-auto min-w-0 pt-[18px]">
          <p className="text-[13.5px] text-dm-text-3">Last question</p>
          <p className="truncate">{repo.last_chat_title}</p>
        </div>
      )}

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
