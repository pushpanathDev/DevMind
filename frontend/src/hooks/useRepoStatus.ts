import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, deleteRepo, getRepo, reindexRepo, streamRepoStatus } from "@/lib/api";
import type { Repo } from "@/lib/types";

/** Indexing steps in the order the backend reports them. */
const STEP_IDS = ["clone", "parse", "chunk", "embed", "index"];

/** Totals reported by the steps; null until the step is done. */
export interface IndexCounts {
  files: number | null;
  chunks: number | null;
  callLinks: number | null;
}

const NO_COUNTS: IndexCounts = { files: null, chunks: null, callLinks: null };

/** One repo, kept up to date by its live status stream. */
export function useRepoStatus(id: string) {
  const [repo, setRepo] = useState<Repo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  /** Null until the first event: a page opened during indexing does not know the step yet. */
  const [activeStep, setActiveStep] = useState<number | null>(null);
  const [counts, setCounts] = useState<IndexCounts>(NO_COUNTS);
  const streamRef = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    try {
      setRepo(await getRepo(id));
      setError(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) setNotFound(true);
      else setError(err instanceof ApiError ? err.message : "Failed to load.");
    }
  }, [id]);

  const handleEvent = useCallback((data: Record<string, unknown>) => {
    if ("progress" in data) {
      const progress = data.progress as { step: string; state: string; msg: string };
      const index = STEP_IDS.indexOf(progress.step);
      if (index < 0) return;
      if (progress.state === "start") setActiveStep(index);
      if (progress.state === "done") {
        setActiveStep(index + 1);
        // The message starts with the total, such as "142 chunks".
        const total = parseInt(progress.msg, 10);
        if (progress.step === "parse") setCounts((old) => ({ ...old, files: total }));
        if (progress.step === "chunk") setCounts((old) => ({ ...old, chunks: total }));
        if (progress.step === "index") setCounts((old) => ({ ...old, callLinks: total }));
      }
      return;
    }
    if (data.error === "not_found") {
      void refresh();
      return;
    }
    if (typeof data.status === "string") setRepo(data as unknown as Repo);
  }, [refresh]);

  const startStream = useCallback(() => {
    streamRef.current?.abort();
    const controller = new AbortController();
    streamRef.current = controller;
    setActiveStep(null);
    setCounts(NO_COUNTS);
    // If the stream fails, load the repo once with a normal request.
    void streamRepoStatus(id, handleEvent, controller.signal).catch(() => {
      if (!controller.signal.aborted) void refresh();
    });
  }, [handleEvent, id, refresh]);

  useEffect(() => {
    void refresh();
    startStream();
    return () => streamRef.current?.abort();
  }, [refresh, startStream]);

  const reindex = async () => {
    setRepo(await reindexRepo(id));
    startStream();
  };

  const remove = () => deleteRepo(id);

  return { repo, error, notFound, activeStep, counts, refresh, reindex, remove };
}
