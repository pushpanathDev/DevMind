import { useCallback, useEffect, useState } from "react";
import { listFiles } from "@/lib/api";
import type { RepoFile } from "@/lib/types";

export interface RepoFiles {
  files: RepoFile[];
  status: "loading" | "ready" | "failed";
  reload: () => void;
}

/** The indexed files of a repo. */
export function useRepoFiles(repoId: string): RepoFiles {
  const [files, setFiles] = useState<RepoFile[]>([]);
  const [status, setStatus] = useState<RepoFiles["status"]>("loading");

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

  return { files, status, reload };
}
