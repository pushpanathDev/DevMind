import type { RepoFiles } from "@/hooks/useRepoFiles";
import type { SideView } from "@/lib/sources";
import type { Repo } from "@/lib/types";
import { CodePanel } from "./CodePanel";
import { FilesPanel } from "./FilesPanel";

interface Props {
  repo: Repo;
  repoFiles: RepoFiles;
  view: SideView;
  onViewChange: (view: SideView) => void;
  onPickFile: (path: string) => void;
  /** Set when the side is shown as a panel over the page. */
  onClose?: () => void;
}

/** The right side of the chat: the files or the code of one source. */
export function CodeSide({ repo, repoFiles, view, onViewChange, onPickFile, onClose }: Props) {
  if (view.kind === "files") return <FilesPanel repoId={repo.id} repoFiles={repoFiles} onPick={onPickFile} onClose={onClose} />;
  return (
    <CodePanel
      repo={repo}
      contexts={view.contexts}
      source={view.source}
      onMove={(index) => onViewChange({ ...view, source: { ...view.source, index, lines: null } })}
      onOpenFiles={() => onViewChange({ kind: "files" })}
      onClose={onClose}
    />
  );
}
