import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, deleteRepo, getRepo, reindexRepo, streamRepoStatus } from "@/lib/api";
import type { Repo } from "@/lib/types";

/** Indexing steps in the order the backend reports them. */
const STEP_IDS = ["clone", "parse", "chunk", "embed", "index"];

/** One repo, kept up to date by its live status stream. */
export function useRepoStatus(id: string) {
  const [repo, setRepo] = useState<Repo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [activeStep, setActiveStep] = useState(0);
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
      const progress = data.progress as { step: string; state: string };
      const index = STEP_IDS.indexOf(progress.step);
      if (index < 0) return;
      if (progress.state === "start") setActiveStep(index);
      if (progress.state === "done") setActiveStep(index + 1);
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
    setActiveStep(0);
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

  return { repo, error, notFound, activeStep, refresh, reindex, remove };
}
