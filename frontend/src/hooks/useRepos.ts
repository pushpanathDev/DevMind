import { useCallback, useEffect, useRef, useState } from "react";
import { createRepo, deleteRepo, listRepos, reindexRepo } from "@/lib/api";
import { getSavedRepos, saveRepos } from "@/lib/savedRepos";
import type { Repo } from "@/lib/types";

const ACTIVE_POLL_MS = 4_000;
const IDLE_POLL_MS = 30_000;
const SLOW_AFTER_MS = 3_000;
/** The card needs this long to fade out, so it stays in the list until then. The same as in RepoCard. */
const COLLAPSE_MS = 250;
const MESSAGE_MS = 6_000;

/** The user's repos, polled faster while one of them is being indexed. */
export function useRepos() {
  const [repos, setRepos] = useState<Repo[]>(() => getSavedRepos() ?? []);
  const [loading, setLoading] = useState(() => getSavedRepos() === null);
  const [loadFailed, setLoadFailed] = useState(false);
  /** True once the first request has taken longer than 3 seconds. */
  const [slow, setSlow] = useState(false);
  /** Repos being deleted: their cards are collapsed but still in the list. */
  const [collapsedIds, setCollapsedIds] = useState<string[]>([]);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  // Deleted on the server: a slow poll must not bring them back.
  const deletedRef = useRef<Set<string>>(new Set());

  const refresh = useCallback(async () => {
    try {
      const list = (await listRepos()) ?? [];
      const kept: Repo[] = [];
      for (const repo of list) {
        if (!deletedRef.current.has(repo.id)) kept.push(repo);
      }
      setRepos(kept);
      saveRepos(kept);
      setLoadFailed(false);
    } catch {
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (!loading) return;
    const timer = setTimeout(() => setSlow(true), SLOW_AFTER_MS);
    return () => clearTimeout(timer);
  }, [loading]);

  useEffect(() => {
    const hasActive = repos.some((r) => r.status === "indexing" || r.status === "pending");
    const timer = setInterval(refresh, hasActive ? ACTIVE_POLL_MS : IDLE_POLL_MS);
    return () => clearInterval(timer);
  }, [refresh, repos]);

  const reload = () => {
    setLoading(true);
    setSlow(false);
    void refresh();
  };

  const add = async (gitUrl: string) => {
    const repo = await createRepo(gitUrl);
    saveRepos(null);
    return repo;
  };

  const reindex = async (id: string) => {
    await reindexRepo(id);
    saveRepos(null);
  };

  const remove = async (repo: Repo) => {
    setDeleteError(null);
    setCollapsedIds((ids) => [...ids, repo.id]);
    const collapsed = new Promise((resolve) => setTimeout(resolve, COLLAPSE_MS));
    try {
      await deleteRepo(repo.id);
      saveRepos(null);
      await collapsed;
      deletedRef.current.add(repo.id);
      setRepos((items) => items.filter((item) => item.id !== repo.id));
    } catch {
      setDeleteError(`Could not delete ${repo.name}. Please try again.`);
      setTimeout(() => setDeleteError(null), MESSAGE_MS);
    } finally {
      // On failure the card opens again in its old place.
      setCollapsedIds((ids) => ids.filter((id) => id !== repo.id));
    }
  };

  return {
    repos, loading, loadFailed, slow, collapsedIds, deleteError,
    reload, add, remove, reindex,
  };
}
