"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { useRouter } from "next/navigation";
import { Search } from "lucide-react";
import { listRepos } from "@/lib/api";
import { isAuthenticated } from "@/lib/auth";
import type { Repo } from "@/lib/types";
import { StatusBadge } from "./StatusBadge";
import { repoSlug } from "@/lib/utils";

interface Props { open: boolean; onClose: () => void }

export function CommandPalette({ open, onClose }: Props) {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [repos, setRepos] = useState<Repo[]>([]);
  const [active, setActive] = useState(0);

  useEffect(() => {
    if (!open || !isAuthenticated()) return;

    let cancelled = false;
    listRepos()
      .then((items) => {
        if (!cancelled) setRepos(Array.isArray(items) ? items : []);
      })
      .catch(() => {
        if (!cancelled) setRepos([]);
      });

    return () => { cancelled = true; };
  }, [open]);
  useEffect(() => { if (open) { setQuery(""); setActive(0); setTimeout(() => inputRef.current?.focus(), 50); } }, [open]);

  const filtered = repos.filter((r) => !query || r.name.toLowerCase().includes(query.toLowerCase()) || r.git_url.toLowerCase().includes(query.toLowerCase()));

  const navigate = useCallback((repo: Repo) => { router.push(`/repos/${repo.id}`); onClose(); }, [router, onClose]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, filtered.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
    else if (e.key === "Enter" && filtered[active]) navigate(filtered[active]);
    else if (e.key === "Escape") onClose();
  };

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center px-4 pt-[15vh]" onClick={onClose}>
      <div className="absolute inset-0 bg-black/60" />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Jump to a repo"
        className="relative w-full max-w-lg animate-scale-in overflow-hidden rounded-2xl border border-dm-border-strong bg-dm-surface shadow-modal"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-dm-border px-4">
          <Search aria-hidden="true" className="h-4 w-4 flex-shrink-0 text-dm-text-3" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => { setQuery(e.target.value); setActive(0); }}
            onKeyDown={handleKeyDown}
            aria-label="Search repositories"
            placeholder="Search repositories…"
            className="h-[52px] min-w-0 flex-1 bg-transparent px-1 text-base text-dm-text-1 -outline-offset-2 placeholder:text-dm-text-3"
          />
          <kbd className="font-mono text-[13px] text-dm-text-3">esc</kbd>
        </div>
        <div className="max-h-72 overflow-y-auto py-1">
          {filtered.length === 0 ? (
            <p className="px-4 py-8 text-center text-sm text-dm-text-2">
              {repos.length === 0 ? "No repositories yet" : `No results for "${query}"`}
            </p>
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
      </div>
    </div>
  );
}
