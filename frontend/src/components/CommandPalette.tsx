"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { useRouter } from "next/navigation";
import { Search, ArrowRight, GitBranch } from "lucide-react";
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
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-[15vh] px-4" onClick={onClose}>
      <div className="absolute inset-0 bg-black/50 backdrop-blur-sm" />
      <div className="relative w-full max-w-lg rounded-lg border border-dm-border bg-dm-surface shadow-modal animate-scale-in overflow-hidden" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2 px-3 py-2.5 border-b border-dm-border">
          <Search className="h-4 w-4 text-dm-text-3 flex-shrink-0" />
          <input ref={inputRef} value={query} onChange={(e) => { setQuery(e.target.value); setActive(0); }} onKeyDown={handleKeyDown}
            placeholder="Search repositories…" className="flex-1 bg-transparent text-[13px] text-dm-text-1 placeholder:text-dm-text-3 focus:outline-none" />
          <kbd className="text-[9px] font-mono text-dm-text-3/50 border border-dm-border rounded px-1 py-0.5">esc</kbd>
        </div>
        <div className="max-h-64 overflow-y-auto py-1">
          {filtered.length === 0 ? (
            <p className="text-center text-[12px] text-dm-text-3 py-8">{repos.length === 0 ? "No repositories indexed" : `No results for "${query}"`}</p>
          ) : filtered.map((repo, i) => (
            <button key={repo.id} onClick={() => navigate(repo)} onMouseEnter={() => setActive(i)}
              className={`w-full flex items-center gap-2.5 px-3 py-2 text-left transition-colors ${i === active ? "bg-dm-accent-subtle" : "hover:bg-dm-elevated"}`}>
              <GitBranch className={`h-3.5 w-3.5 flex-shrink-0 ${i === active ? "text-dm-accent" : "text-dm-text-3"}`} />
              <div className="flex-1 min-w-0">
                <p className="text-[12px] font-medium text-dm-text-1 truncate">{repo.name}</p>
                <p className="text-[10px] text-dm-text-3 truncate">{repoSlug(repo.git_url)}</p>
              </div>
              <StatusBadge status={repo.status} />
              {i === active && <ArrowRight className="h-3 w-3 text-dm-accent flex-shrink-0" />}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
