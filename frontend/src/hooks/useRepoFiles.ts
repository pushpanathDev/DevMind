import { useCallback, useEffect, useState } from "react";
import { getCity, listFiles, listMainParts } from "@/lib/api";
import type { CityFile, MainPart, RepoFile } from "@/lib/types";

export interface RepoFiles {
  files: RepoFile[];
  status: "loading" | "ready" | "failed";
  reload: () => void;
  /** Best first. Null until the answer is there or has failed. */
  mainParts: MainPart[] | null;
  /** The files as buildings, for the search animation. Null when there are none. */
  city: CityFile[] | null;
}

/** The indexed files of a repo, its main functions and its city. */
export function useRepoFiles(repoId: string): RepoFiles {
  const [files, setFiles] = useState<RepoFile[]>([]);
  const [status, setStatus] = useState<RepoFiles["status"]>("loading");
  const [mainParts, setMainParts] = useState<MainPart[] | null>(null);
  const [city, setCity] = useState<CityFile[] | null>(null);

  const reload = useCallback(async () => {
    setStatus("loading");
    try {
      // Nothing comes back when the login has expired: the login page opens.
      setFiles((await listFiles(repoId)) ?? []);
      setStatus("ready");
    } catch {
      setStatus("failed");
    }
  }, [repoId]);

  useEffect(() => {
    void reload();
  }, [reload]);

  useEffect(() => {
    let left = false;
    setMainParts(null);
    setCity(null);
    listMainParts(repoId).then(
      // Nothing comes back when the login has expired.
      (parts) => { if (!left) setMainParts(parts ?? []); },
      () => { if (!left) setMainParts([]); },
    );
    getCity(repoId).then(
      (answer) => { if (!left && answer?.files?.length) setCity(answer.files); },
      // An older backend has no city. The animation works without it.
      () => {},
    );
    return () => {
      left = true;
    };
  }, [repoId]);

  return { files, status, reload, mainParts, city };
}
