"use client";

import { useState, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import { Search } from "lucide-react";
import { listRepos } from "@/lib/api";
import type { Repo } from "@/lib/types";
import { StatusBadge } from "./StatusBadge";
import { repoSlug } from "@/lib/utils";

/** Mounted while it is open. Native dialog: it holds the focus, closes on Escape and gives the focus back. */
export function CommandPalette({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");
  const [repos, setRepos] = useState<Repo[]>([]);
  const [status, setStatus] = useState<"loading" | "ready" | "failed">("loading");
  const [active, setActive] = useState(0);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog && !dialog.open) dialog.showModal();

    let cancelled = false;
    listRepos()
      .then((items) => {
        // Nothing comes back when the login has expired: the login page opens.
        if (cancelled || !items) return;
        setRepos(items);
        setStatus("ready");
      })
      .catch(() => {
        if (!cancelled) setStatus("failed");
      });

    return () => { cancelled = true; };
  }, []);

  const wanted = query.toLowerCase();
  const filtered = repos.filter((repo) =>
    repo.name.toLowerCase().includes(wanted) || repo.git_url.toLowerCase().includes(wanted),
  );

  let emptyText = `No results for "${query}"`;
  if (status === "loading") emptyText = "Loading your repositories";
  else if (status === "failed") emptyText = "Could not load your repositories.";
  else if (repos.length === 0) emptyText = "No repositories yet";

  const navigate = (repo: Repo) => {
    router.push(`/repos/${repo.id}`);
    onClose();
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((row) => Math.max(Math.min(row + 1, filtered.length - 1), 0));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((row) => Math.max(row - 1, 0));
    } else if (e.key === "Enter" && filtered[active]) {
      navigate(filtered[active]);
    }
  };

  return (
    <dialog
      ref={dialogRef}
      aria-label="Jump to a repo"
      onClose={onClose}
      onClick={(e) => { if (e.target === e.currentTarget) e.currentTarget.close(); }}
      className="mx-auto mb-auto mt-[15vh] w-[calc(100%-32px)] max-w-lg animate-scale-in overflow-hidden rounded-2xl border border-dm-border-strong bg-dm-surface text-dm-text-1 shadow-modal backdrop:bg-black/60"
    >
      <div className="flex items-center gap-2 border-b border-dm-border px-4">
        <Search aria-hidden="true" className="h-4 w-4 flex-shrink-0 text-dm-text-3" />
        <input
          value={query}
          onChange={(e) => { setQuery(e.target.value); setActive(0); }}
          onKeyDown={handleKeyDown}
          aria-label="Search repositories"
          placeholder="Search repositories…"
          className="h-[52px] min-w-0 flex-1 bg-transparent px-1 text-base text-dm-text-1 outline-none placeholder:text-dm-text-3"
        />
        <kbd className="font-mono text-[13px] text-dm-text-3">esc</kbd>
      </div>
      <div className="max-h-72 overflow-y-auto py-1">
        {filtered.length === 0 ? (
          <p role="status" className="px-4 py-8 text-center text-sm text-dm-text-2">{emptyText}</p>
        ) : filtered.map((repo, i) => (
          <button
            key={repo.id}
            type="button"
            onClick={() => navigate(repo)}
            onMouseEnter={() => setActive(i)}
            className={`flex min-h-[52px] w-full items-center gap-3 px-4 text-left text-sm -outline-offset-2 ${i === active ? "bg-dm-border" : ""}`}
          >
            <span className="min-w-0 flex-1 truncate font-medium">{repoSlug(repo.git_url)}</span>
            <StatusBadge status={repo.status} />
          </button>
        ))}
      </div>
    </dialog>
  );
}
