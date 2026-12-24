import { useCallback, useEffect, useState } from "react";
import { listFiles, listMainParts } from "@/lib/api";
import type { MainPart, RepoFile } from "@/lib/types";

export interface RepoFiles {
  files: RepoFile[];
  status: "loading" | "ready" | "failed";
  reload: () => void;
  /** Best first. Null until the answer is there or has failed. */
  mainParts: MainPart[] | null;
}

/** The indexed files of a repo and its main functions. */
export function useRepoFiles(repoId: string): RepoFiles {
  const [files, setFiles] = useState<RepoFile[]>([]);
  const [status, setStatus] = useState<RepoFiles["status"]>("loading");
  const [mainParts, setMainParts] = useState<MainPart[] | null>(null);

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
    listMainParts(repoId).then(
      // Nothing comes back when the login has expired.
      (parts) => { if (!left) setMainParts(parts ?? []); },
      () => { if (!left) setMainParts([]); },
    );
    return () => {
      left = true;
    };
  }, [repoId]);

  return { files, status, reload, mainParts };
}
