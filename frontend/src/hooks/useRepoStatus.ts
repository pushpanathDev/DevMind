import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, deleteRepo, getRepo, reindexRepo, streamRepoStatus } from "@/lib/api";
import type { Learned } from "@/lib/film/scene";
import { getReadyRepo, saveRepos } from "@/lib/savedRepos";
import type { Repo } from "@/lib/types";
import { useRepoFilm } from "./useRepoFilm";

/** Indexing steps in the order the backend reports them. */
const STEP_IDS = ["clone", "parse", "chunk", "embed", "index"];

/** Totals reported by the steps; null until the step is done. */
export interface IndexCounts {
  files: number | null;
  chunks: number | null;
  callLinks: number | null;
}

/** How often the repo is asked for when its status stream is gone. */
const POLL_MS = 10_000;

const NO_COUNTS: IndexCounts = { files: null, chunks: null, callLinks: null };

/** One repo, kept up to date by its live status stream. */
export function useRepoStatus(id: string) {
  const [repo, setRepo] = useState<Repo | null>(() => getReadyRepo(id));
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  /** Null until the first event: a page opened during indexing does not know the step yet. */
  const [activeStep, setActiveStep] = useState<number | null>(null);
  const [counts, setCounts] = useState<IndexCounts>(NO_COUNTS);
  /** How far the embed step is; null until its first report. */
  const [learned, setLearned] = useState<Learned | null>(null);
  /** The status stream has ended or failed. */
  const [streamOver, setStreamOver] = useState(false);
  const streamRef = useRef<AbortController | null>(null);
  const { film, ask: askFilm, reset: resetFilm } = useRepoFilm(id, repo?.status);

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
      const progress = data.progress as { step: string; state: string; msg: string; sample?: Learned };
      const index = STEP_IDS.indexOf(progress.step);
      if (index < 0) return;
      if (progress.state === "start" || progress.state === "progress") setActiveStep(index);
      if (progress.state === "progress" && progress.sample) setLearned(progress.sample);
      if (progress.state === "done") {
        setActiveStep(index + 1);
        // The message starts with the total, such as "142 chunks".
        const total = parseInt(progress.msg, 10);
        if (progress.step === "parse") setCounts((old) => ({ ...old, files: total }));
        if (progress.step === "chunk") setCounts((old) => ({ ...old, chunks: total }));
        if (progress.step === "index") setCounts((old) => ({ ...old, callLinks: total }));
        // The files are read just after the clone, so they can be missing in the first answer.
        void askFilm(progress.step !== "clone");
      }
      return;
    }
    if (data.error === "not_found") {
      void refresh();
      return;
    }
    if (typeof data.status === "string") setRepo(data as unknown as Repo);
  }, [askFilm, refresh]);

  const startStream = useCallback(() => {
    streamRef.current?.abort();
    const controller = new AbortController();
    streamRef.current = controller;
    setActiveStep(null);
    setCounts(NO_COUNTS);
    setLearned(null);
    setStreamOver(false);
    const handleEnd = () => {
      if (controller.signal.aborted) return;
      setActiveStep(null);
      setStreamOver(true);
      void refresh();
    };
    streamRepoStatus(id, handleEvent, controller.signal).then(handleEnd, handleEnd);
  }, [handleEvent, id, refresh]);

  useEffect(() => {
    void refresh();
    startStream();
    return () => streamRef.current?.abort();
  }, [refresh, startStream]);

  // Without the stream, ask for the repo until it is ready or failed.
  const busy = repo?.status === "pending" || repo?.status === "indexing";
  useEffect(() => {
    if (!streamOver || !busy) return;
    const timer = setInterval(refresh, POLL_MS);
    return () => clearInterval(timer);
  }, [busy, refresh, streamOver]);

  const reindex = async () => {
    setRepo(await reindexRepo(id));
    saveRepos(null);
    resetFilm();
    startStream();
  };

  const remove = async () => {
    await deleteRepo(id);
    saveRepos(null);
  };

  return { repo, error, notFound, activeStep, counts, learned, film, refresh, reindex, remove };
}
