import { useCallback, useEffect, useRef, useState } from "react";
import { getRepoFilm } from "@/lib/api";
import type { FilmData, RepoStatus } from "@/lib/types";

export interface RepoFilm {
  data: FilmData | null;
  /** The files should be known by now, but there are none: no film for this repo. */
  missing: boolean;
  /** The page was opened when some of the data was already there. */
  openedLate: boolean;
}

/** The data for the film of a repo being added. ask() is called when a step of the backend is done. */
export function useRepoFilm(id: string, status: RepoStatus | undefined) {
  const [data, setData] = useState<FilmData | null>(null);
  const [missing, setMissing] = useState(false);
  const [openedLate, setOpenedLate] = useState(false);
  /** It is settled if the page was opened late: by the first answer, or because the repo was still queued. */
  const startKnown = useRef(false);
  const busySeen = useRef(false);
  const requestRef = useRef<AbortController | null>(null);

  const ask = useCallback(async (filesExpected: boolean) => {
    // Only the newest answer counts.
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    const answer = await getRepoFilm(id, controller.signal).catch(() => null);
    if (controller.signal.aborted) return;
    const found = answer?.files?.length ? answer : null;
    if (!startKnown.current) {
      startKnown.current = true;
      setOpenedLate(found !== null);
    }
    if (found) setData(found);
    else if (filesExpected) setMissing(true);
  }, [id]);

  /** Forgets everything: the repo is read again from the start. */
  const reset = useCallback(() => {
    requestRef.current?.abort();
    startKnown.current = true;
    setData(null);
    setMissing(false);
    setOpenedLate(false);
  }, []);

  useEffect(() => {
    if (status === "pending") startKnown.current = true;
    if (status === "indexing" && !startKnown.current) void ask(false);
    // The last step may have been saved only after its event, or the event was missed.
    if (status === "ready" && busySeen.current) void ask(true);
    busySeen.current = status === "pending" || status === "indexing";
  }, [ask, status]);

  useEffect(() => () => requestRef.current?.abort(), []);

  const film: RepoFilm = { data, missing, openedLate };
  return { film, ask, reset };
}
